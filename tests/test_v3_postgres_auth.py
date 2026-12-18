import os
import unittest
from unittest.mock import MagicMock, patch

from cloud.auth import InMemoryAuthStore, PostgresAuthStore, hash_password
from cloud.main import create_app
from cloud.schemas import UserRole


class V3PostgresAuthTests(unittest.TestCase):
    def test_create_app_selects_postgres_when_env_set(self):
        with patch.dict(
            os.environ,
            {
                "MAHAGOV_PG_URL": "postgresql://u:p@localhost:5432/db",
                "MAHAGOV_JWT_SECRET": "a" * 32,
            },
        ):
            app = create_app()
            self.assertIsInstance(app.state.auth_store, PostgresAuthStore)

    def test_create_app_requires_jwt_secret_in_postgres_mode(self):
        with patch.dict(os.environ, {"MAHAGOV_PG_URL": "postgresql://u:p@localhost:5432/db"}, clear=True):
            with self.assertRaises(RuntimeError):
                create_app()

    def test_create_app_defaults_to_inmemory_when_env_unset(self):
        env = {k: v for k, v in os.environ.items() if k != "MAHAGOV_PG_URL"}
        with patch.dict(os.environ, env, clear=True):
            app = create_app()
            self.assertIsInstance(app.state.auth_store, InMemoryAuthStore)

    def test_postgres_auth_store_authenticate_and_revoke(self):
        store = PostgresAuthStore("postgresql://u:p@localhost:5432/db")
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.transaction.return_value.__enter__.return_value = None

        # Authenticate valid user
        mock_conn.execute.return_value.fetchone.return_value = {
            "user_id": "u-1",
            "username": "admin",
            "password_hash": hash_password("secret"),
            "role": "ADMIN",
            "is_active": True,
        }
        with patch.object(store, "_connect", return_value=mock_conn):
            user = store.authenticate("admin", "secret")
            self.assertIsNotNone(user)
            self.assertEqual(user["role"], UserRole.ADMIN)

        # Revoke device
        mock_conn.execute.return_value.fetchone.return_value = {"device_id": "dev-1"}
        with patch.object(store, "_connect", return_value=mock_conn):
            self.assertTrue(store.revoke_device("dev-1"))
