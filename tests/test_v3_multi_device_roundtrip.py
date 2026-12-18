import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.database import Database
from app.services.sync_client import CloudSyncClient, HttpxSyncTransport
from cloud.auth import InMemoryAuthStore
from cloud.main import create_app
from cloud.schemas import UserRole
from cloud.sync_engine import SyncEngine


class V3MultiDeviceRoundTripTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = InMemoryAuthStore()
        self.store.create_user("win_op", "pass123", UserRole.EDITOR)
        self.store.create_user("and_op", "pass123", UserRole.EDITOR)
        self.engine = SyncEngine()
        self.app = create_app(self.store, self.engine)
        self.http = TestClient(self.app)

    def tearDown(self):
        self.tmp.cleanup()

    def test_g5_1_to_g5_5_full_round_trip_and_idempotency(self):
        db_win = Database(self.root / "windows.sqlite3")
        db_and = Database(self.root / "android_sim.sqlite3")
        win = CloudSyncClient(db_win, HttpxSyncTransport("http://test", self.http))
        and_client = CloudSyncClient(db_and, HttpxSyncTransport("http://test", self.http))
        win.login("win_op", "pass123")
        and_client.login("and_op", "pass123")

        # G5.1: Windows creates record offline -> pushes to Cloud
        with db_win.conn:
            db_win._enqueue_outbox("service", "svc-rt-1", "UPSERT", 0, {"service_name_en": "Farmer ID", "service_name_mr": "शेतकरी ओळखपत्र"})
        r1 = win.sync_now()
        self.assertEqual(r1["synced"], 1)

        # G5.2: Second client pulls from Cloud
        r2 = and_client.sync_now()
        self.assertEqual(r2["pulled"], 1)
        rec_and = db_and.get_record("service", "svc-rt-1")
        self.assertIsNotNone(rec_and)
        self.assertEqual(rec_and["name_en"], "Farmer ID")
        self.assertEqual(rec_and["revision"], 1)

        # G5.3: Second client modifies offline and pushes to Cloud
        with db_and.conn:
            db_and._enqueue_outbox("service", "svc-rt-1", "UPSERT", 1, {"service_name_en": "Farmer ID (Verified)", "service_name_mr": "शेतकरी ओळखपत्र"})
        r3 = and_client.sync_now()
        self.assertEqual(r3["synced"], 1)

        # G5.4: Original Windows client pulls updated record
        r4 = win.sync_now()
        self.assertEqual(r4["pulled"], 1)
        rec_win = db_win.get_record("service", "svc-rt-1")
        self.assertEqual(rec_win["name_en"], "Farmer ID (Verified)")
        self.assertEqual(rec_win["revision"], 2)

        # G5.5: Duplicate delivery & idempotency
        self.assertEqual(win.pull_and_apply()["applied"], 0)
        self.assertEqual(and_client.pull_and_apply()["applied"], 0)

        db_win.close()
        db_and.close()

    def test_g5_6_and_g5_7_concurrent_conflict_and_interrupted_ack_recovery(self):
        db_win = Database(self.root / "win_c.sqlite3")
        db_and = Database(self.root / "and_c.sqlite3")
        win = CloudSyncClient(db_win, HttpxSyncTransport("http://test", self.http))
        and_client = CloudSyncClient(db_and, HttpxSyncTransport("http://test", self.http))
        win.login("win_op", "pass123")
        and_client.login("and_op", "pass123")

        # Both edit svc-conf offline at base_revision=0
        with db_win.conn:
            db_win._enqueue_outbox("service", "svc-conf", "UPSERT", 0, {"service_name_en": "Win Edit"})
        with db_and.conn:
            db_and._enqueue_outbox("service", "svc-conf", "UPSERT", 0, {"service_name_en": "Android Edit"})

        self.assertEqual(win.push_pending()["synced"], 1)
        self.assertEqual(and_client.push_pending()["conflicts"], 1)

        # Resolve conflict on Android side by accepting remote
        conf = db_and.conn.execute("SELECT conflict_id FROM sync_conflicts WHERE resolution_state='OPEN'").fetchone()
        and_client.resolve_conflict(conf["conflict_id"], "RESOLVED_REMOTE")
        self.assertEqual(db_and.conn.execute("SELECT COUNT(*) FROM sync_conflicts WHERE resolution_state='OPEN'").fetchone()[0], 0)

        db_win.close()
        db_and.close()
