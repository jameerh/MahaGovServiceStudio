import unittest
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from cloud.auth import InMemoryAuthStore, create_access_token, hash_refresh_token
from cloud.main import create_app
from cloud.schemas import UserRole


class V3CloudFoundationTests(unittest.TestCase):
    def setUp(self):
        self.store = InMemoryAuthStore()
        self.store.create_user("viewer", "pass123", UserRole.VIEWER)
        self.store.create_user("editor", "pass123", UserRole.EDITOR)
        self.store.create_user("reviewer", "pass123", UserRole.REVIEWER)
        self.store.create_user("admin", "pass123", UserRole.ADMIN)
        self.app = create_app(self.store)
        self.client = TestClient(self.app)

    def test_postgres_migration_contains_all_eight_tables_and_triggers(self):
        sql = Path("cloud/migrations/001_v3_initial.sql").read_text(encoding="utf-8")
        for table in (
            "records",
            "gr_evidence",
            "gr_metadata_revisions",
            "gr_documents",
            "service_gr_links",
            "audit_events",
            "sync_operations",
            "devices",
        ):
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {table}", sql)
        self.assertIn("trg_pg_gr_revision_immutable", sql)
        self.assertIn("trg_pg_gr_document_immutable", sql)
        self.assertIn("trg_pg_audit_immutable", sql)
        self.assertIn("server_revision BIGSERIAL UNIQUE NOT NULL", sql)

    def test_health_endpoint(self):
        res = self.client.get("/api/v1/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "ok")

    def test_login_and_refresh_rotation_and_reuse_detection(self):
        login = self.client.post(
            "/api/v1/auth/login",
            json={"username": "editor", "password": "pass123", "device_id": "dev-1"},
        )
        self.assertEqual(login.status_code, 200)
        data = login.json()
        old_refresh = data["refresh_token"]
        # Stored hashed, not plaintext
        self.assertNotIn(old_refresh, self.store.refresh_tokens)
        self.assertIn(hash_refresh_token(old_refresh), self.store.refresh_tokens)

        # Rotate
        ref = self.client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": old_refresh, "device_id": "dev-1"},
        )
        self.assertEqual(ref.status_code, 200)
        new_refresh = ref.json()["refresh_token"]
        self.assertNotEqual(new_refresh, old_refresh)

        # Reuse of old refresh token must fail and revoke device
        reuse = self.client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": old_refresh, "device_id": "dev-1"},
        )
        self.assertEqual(reuse.status_code, 401)
        self.assertFalse(self.store.is_device_active("dev-1"))

    def test_device_isolation_and_revocation(self):
        login = self.client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "pass123", "device_id": "admin-dev"},
        )
        admin_token = login.json()["access_token"]

        ed_login = self.client.post(
            "/api/v1/auth/login",
            json={"username": "editor", "password": "pass123", "device_id": "ed-dev"},
        )
        ed_token = ed_login.json()["access_token"]

        # Device mismatch on refresh rejected
        mismatch = self.client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": ed_login.json()["refresh_token"], "device_id": "other-dev"},
        )
        self.assertEqual(mismatch.status_code, 401)

        # Admin revokes ed-dev
        rev = self.client.post(
            "/api/v1/devices/ed-dev/revoke",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(rev.status_code, 200)

        # Revoked device's access token is rejected
        blocked = self.client.get(
            "/api/v1/rbac/editor",
            headers={"Authorization": f"Bearer {ed_token}"},
        )
        self.assertEqual(blocked.status_code, 401)

    def test_expired_access_token_rejected(self):
        self.store.register_device("u1", "dev-exp", "Win", "Windows")
        expired = create_access_token("u1", UserRole.VIEWER, "dev-exp", expires_delta=timedelta(seconds=-5))
        res = self.client.get("/api/v1/rbac/viewer", headers={"Authorization": f"Bearer {expired}"})
        self.assertEqual(res.status_code, 401)

    def test_four_role_authorization_enforced(self):
        tokens = {}
        for role_name in ("viewer", "editor", "reviewer", "admin"):
            r = self.client.post(
                "/api/v1/auth/login",
                json={"username": role_name, "password": "pass123", "device_id": f"dev-{role_name}"},
            )
            tokens[role_name] = r.json()["access_token"]

        # Viewer can only access viewer
        self.assertEqual(self.client.get("/api/v1/rbac/viewer", headers={"Authorization": f"Bearer {tokens['viewer']}"}).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/rbac/editor", headers={"Authorization": f"Bearer {tokens['viewer']}"}).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/rbac/reviewer", headers={"Authorization": f"Bearer {tokens['editor']}"}).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/rbac/admin", headers={"Authorization": f"Bearer {tokens['reviewer']}"}).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/rbac/admin", headers={"Authorization": f"Bearer {tokens['admin']}"}).status_code, 200)
