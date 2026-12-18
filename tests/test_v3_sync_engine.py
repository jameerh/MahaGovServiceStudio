import concurrent.futures
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from cloud.auth import InMemoryAuthStore
from cloud.main import create_app
from cloud.schemas import UserRole
from cloud.sync_engine import SyncEngine


class V3SyncEngineTests(unittest.TestCase):
    def setUp(self):
        self.store = InMemoryAuthStore()
        self.store.create_user("editor1", "pass123", UserRole.EDITOR)
        self.store.create_user("editor2", "pass123", UserRole.EDITOR)
        self.store.create_user("admin", "pass123", UserRole.ADMIN)
        self.engine = SyncEngine()
        self.app = create_app(self.store, self.engine)
        self.client = TestClient(self.app)

    def _login(self, username: str, device_id: str) -> str:
        res = self.client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "pass123", "device_id": device_id},
        )
        return res.json()["access_token"]

    def test_migration_002_has_commit_ordered_counter_tombstone_and_checkpoints(self):
        sql = Path("cloud/migrations/002_v3_sync_engine.sql").read_text(encoding="utf-8")
        self.assertIn("sync_revision_counter", sql)
        self.assertIn("deleted_at TIMESTAMPTZ", sql)
        self.assertIn("device_sync_checkpoints", sql)

    def test_two_devices_conflict_detection_no_silent_overwrite(self):
        t1 = self._login("editor1", "dev-1")
        t2 = self._login("editor2", "dev-2")

        # Device 1 creates svc-1 at base_revision=0 -> server_revision=1
        r1 = self.client.post(
            "/api/v1/sync/push",
            headers={"Authorization": f"Bearer {t1}"},
            json={
                "operations": [{
                    "operation_id": "op-1",
                    "entity_kind": "service",
                    "entity_id": "svc-1",
                    "operation_type": "UPSERT",
                    "base_revision": 0,
                    "payload": {"name_en": "From Dev 1"},
                    "idempotency_key": "op-1",
                }]
            },
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["results"][0]["status"], "APPLIED")

        # Device 2 pushes stale base_revision=0 -> CONFLICT with remote_payload
        r2 = self.client.post(
            "/api/v1/sync/push",
            headers={"Authorization": f"Bearer {t2}"},
            json={
                "operations": [{
                    "operation_id": "op-2",
                    "entity_kind": "service",
                    "entity_id": "svc-1",
                    "operation_type": "UPSERT",
                    "base_revision": 0,
                    "payload": {"name_en": "From Dev 2"},
                    "idempotency_key": "op-2",
                }]
            },
        )
        self.assertEqual(r2.status_code, 200)
        item = r2.json()["results"][0]
        self.assertEqual(item["status"], "CONFLICT")
        self.assertEqual(item["current_entity_revision"], 1)
        self.assertEqual(item["remote_payload"], {"name_en": "From Dev 1"})

    def test_idempotency_replay_and_payload_mismatch_rejection(self):
        t1 = self._login("editor1", "dev-1")
        op = {
            "operation_id": "op-idem",
            "entity_kind": "service",
            "entity_id": "svc-10",
            "operation_type": "UPSERT",
            "base_revision": 0,
            "payload": {"name_en": "Original"},
            "idempotency_key": "idem-1",
        }
        r1 = self.client.post("/api/v1/sync/push", headers={"Authorization": f"Bearer {t1}"}, json={"operations": [op]})
        self.assertEqual(r1.json()["results"][0]["status"], "APPLIED")

        # Same key + same payload -> REPLAYED
        r2 = self.client.post("/api/v1/sync/push", headers={"Authorization": f"Bearer {t1}"}, json={"operations": [op]})
        self.assertEqual(r2.json()["results"][0]["status"], "REPLAYED")
        self.assertEqual(r2.json()["results"][0]["server_revision"], 1)

        # Same key + different payload -> 409 Conflict
        bad_op = dict(op, payload={"name_en": "Tampered"})
        r3 = self.client.post("/api/v1/sync/push", headers={"Authorization": f"Bearer {t1}"}, json={"operations": [bad_op]})
        self.assertEqual(r3.status_code, 409)

    def test_pull_pagination_and_tombstone_delete_propagation(self):
        t1 = self._login("editor1", "dev-1")
        # Push 3 distinct records + 1 delete
        ops = [
            {"operation_id": "o1", "entity_kind": "service", "entity_id": "s1", "operation_type": "UPSERT", "base_revision": 0, "payload": {"n": 1}, "idempotency_key": "k1"},
            {"operation_id": "o2", "entity_kind": "service", "entity_id": "s2", "operation_type": "UPSERT", "base_revision": 0, "payload": {"n": 2}, "idempotency_key": "k2"},
            {"operation_id": "o3", "entity_kind": "service", "entity_id": "s1", "operation_type": "DELETE", "base_revision": 1, "payload": {}, "idempotency_key": "k3"},
        ]
        self.client.post("/api/v1/sync/push", headers={"Authorization": f"Bearer {t1}"}, json={"operations": ops})

        # Paginate with limit=2
        p1 = self.client.get("/api/v1/sync/pull?cursor=0&limit=2", headers={"Authorization": f"Bearer {t1}"}).json()
        self.assertEqual(len(p1["operations"]), 2)
        self.assertTrue(p1["has_more"])
        self.assertEqual(p1["next_cursor"], 2)

        p2 = self.client.get(f"/api/v1/sync/pull?cursor={p1['next_cursor']}&limit=2", headers={"Authorization": f"Bearer {t1}"}).json()
        self.assertEqual(len(p2["operations"]), 1)
        self.assertFalse(p2["has_more"])
        self.assertEqual(p2["operations"][0]["operation_type"], "DELETE")
        self.assertIsNotNone(p2["operations"][0]["deleted_at"])

        # Ack checkpoint
        ack = self.client.post("/api/v1/sync/ack", headers={"Authorization": f"Bearer {t1}"}, json={"cursor": p2["next_cursor"]}).json()
        self.assertEqual(ack["last_acked_revision"], 3)

    def test_revoked_device_cannot_sync(self):
        t_admin = self._login("admin", "admin-dev")
        t_ed = self._login("editor1", "ed-dev")
        self.client.post("/api/v1/devices/ed-dev/revoke", headers={"Authorization": f"Bearer {t_admin}"})

        res = self.client.get("/api/v1/sync/pull?cursor=0", headers={"Authorization": f"Bearer {t_ed}"})
        self.assertEqual(res.status_code, 401)

    def test_concurrent_push_commit_ordered_revisions(self):
        tokens = [self._login("editor1", f"cdev-{i}") for i in range(10)]

        def _push(idx: int):
            return self.client.post(
                "/api/v1/sync/push",
                headers={"Authorization": f"Bearer {tokens[idx]}"},
                json={
                    "operations": [{
                        "operation_id": f"cop-{idx}",
                        "entity_kind": "service",
                        "entity_id": f"csvc-{idx}",
                        "operation_type": "UPSERT",
                        "base_revision": 0,
                        "payload": {"idx": idx},
                        "idempotency_key": f"ckey-{idx}",
                    }]
                },
            ).json()["results"][0]["server_revision"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            revs = list(pool.map(_push, range(10)))

        self.assertEqual(sorted(revs), list(range(1, 11)))
