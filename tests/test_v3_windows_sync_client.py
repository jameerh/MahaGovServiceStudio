import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.database import Database
from app.services.sync_client import CloudSyncClient, HttpxSyncTransport
from cloud.auth import InMemoryAuthStore, create_access_token
from cloud.main import create_app
from cloud.schemas import UserRole
from cloud.sync_engine import SyncEngine


class _FlakyTransport(HttpxSyncTransport):
    def __init__(self, base_url: str, client, fail_on_push_once: bool = False):
        super().__init__(base_url, client=client)
        self.fail_on_push_once = fail_on_push_once

    def request(self, method: str, path: str, json_body=None, headers=None):
        if self.fail_on_push_once and path == "/api/v1/sync/push":
            self.fail_on_push_once = False
            return 503, {"detail": "Simulated network drop"}
        return super().request(method, path, json_body=json_body, headers=headers)


class V3WindowsSyncClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = InMemoryAuthStore()
        self.store.create_user("op1", "pass123", UserRole.EDITOR)
        self.store.create_user("op2", "pass123", UserRole.EDITOR)
        self.store.create_user("admin", "pass123", UserRole.ADMIN)
        self.engine = SyncEngine()
        self.app = create_app(self.store, self.engine)
        self.test_client = TestClient(self.app)

    def tearDown(self):
        self.tmp.cleanup()

    def _new_db(self, name: str) -> Database:
        return Database(self.root / f"{name}.sqlite3")

    def test_offline_capture_restart_and_flaky_push_retry_idempotent(self):
        db = self._new_db("win1")
        # Offline write captured in outbox
        db._enqueue_outbox("service", "svc-1", "UPSERT", 0, {"service_name_en": "Offline Svc"})
        db.conn.commit()
        db.close()

        # Restart with pending outbox
        db = self._new_db("win1")
        transport = _FlakyTransport("http://test", self.test_client, fail_on_push_once=True)
        client = CloudSyncClient(db, transport)
        client.login("op1", "pass123")

        # First push fails due to network drop
        with self.assertRaises(RuntimeError):
            client.push_pending()
        pending = db.conn.execute("SELECT COUNT(*) FROM sync_outbox WHERE sync_state='PENDING'").fetchone()[0]
        self.assertEqual(pending, 1)

        # Retry succeeds with same idempotency_key
        res = client.sync_now()
        self.assertEqual(res["synced"], 1)
        pending_after = db.conn.execute("SELECT COUNT(*) FROM sync_outbox WHERE sync_state='PENDING'").fetchone()[0]
        self.assertEqual(pending_after, 0)
        db.close()

    def test_concurrent_conflict_and_manual_resolution(self):
        db1 = self._new_db("d1")
        db2 = self._new_db("d2")
        c1 = CloudSyncClient(db1, HttpxSyncTransport("http://test", self.test_client))
        c2 = CloudSyncClient(db2, HttpxSyncTransport("http://test", self.test_client))
        c1.login("op1", "pass123")
        c2.login("op2", "pass123")

        with db1.conn:
            db1._enqueue_outbox("service", "svc-c", "UPSERT", 0, {"service_name_en": "From D1"})
        c1.sync_now()

        # D2 also edits svc-c at stale base_revision=0
        with db2.conn:
            db2._enqueue_outbox("service", "svc-c", "UPSERT", 0, {"service_name_en": "From D2"})
        res2 = c2.push_pending()
        self.assertEqual(res2["conflicts"], 1)

        conf = db2.conn.execute("SELECT * FROM sync_conflicts WHERE resolution_state='OPEN'").fetchone()
        self.assertIsNotNone(conf)
        c2.resolve_conflict(conf["conflict_id"], "RESOLVED_LOCAL", base_revision=1)
        res2_retry = c2.sync_now()
        self.assertEqual(res2_retry["synced"], 1)
        db1.close()
        db2.close()

    def test_expired_access_token_auto_refresh_and_revoked_device(self):
        db = self._new_db("auth")
        client = CloudSyncClient(db, HttpxSyncTransport("http://test", self.test_client))
        client.login("op1", "pass123")
        # Force expired access token
        client.access_token = create_access_token("u", UserRole.EDITOR, db.device_id, expires_delta=timedelta(seconds=-5))
        res = client.pull_and_apply()
        self.assertEqual(res["applied"], 0)

        # Revoke device
        self.store.revoke_device(db.device_id)
        with self.assertRaises(Exception):
            client.pull_and_apply()
        db.close()

    def test_large_batch_sync_and_duplicate_inbox_idempotency(self):
        db1 = self._new_db("batch1")
        db2 = self._new_db("batch2")
        c1 = CloudSyncClient(db1, HttpxSyncTransport("http://test", self.test_client))
        c2 = CloudSyncClient(db2, HttpxSyncTransport("http://test", self.test_client))
        c1.login("op1", "pass123")
        c2.login("op2", "pass123")

        with db1.conn:
            for i in range(120):
                db1._enqueue_outbox("service", f"svc-{i}", "UPSERT", 0, {"service_name_en": f"Svc {i}"})
        res1 = c1.sync_now()
        self.assertEqual(res1["synced"], 120)

        res2 = c2.sync_now()
        self.assertEqual(res2["pulled"], 120)
        # Re-pulling does not duplicate
        res2_again = c2.pull_and_apply()
        self.assertEqual(res2_again["applied"], 0)
        db1.close()
        db2.close()
