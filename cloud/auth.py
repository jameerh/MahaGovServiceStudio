from __future__ import annotations

import hashlib
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from cloud.schemas import UserRole

def get_jwt_secret(require_env: bool = False) -> str:
    secret = os.environ.get("MAHAGOV_JWT_SECRET")
    if require_env:
        if not secret or len(secret.encode("utf-8")) < 32:
            raise RuntimeError("MAHAGOV_JWT_SECRET must be set and at least 32 bytes in production.")
        return secret
    return secret or JWT_SECRET


JWT_SECRET = os.environ.get("MAHAGOV_JWT_SECRET") or secrets.token_urlsafe(32)
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_MINUTES = 15
REFRESH_TOKEN_DAYS = 30

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, hex_dk = stored_hash.split("$", 1)
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return secrets.compare_digest(dk.hex(), hex_dk)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(user_id: str, role: UserRole, device_id: str, expires_delta: timedelta | None = None) -> str:
    now = datetime.now(timezone.utc)
    exp = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_MINUTES))
    payload = {
        "sub": user_id,
        "role": role.value,
        "device_id": device_id,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


class InMemoryAuthStore:
    """Thread-safe in-memory auth/device store for unit and FastAPI TestClient verification."""

    def __init__(self):
        self.users: dict[str, dict[str, Any]] = {}
        self.devices: dict[str, dict[str, Any]] = {}
        self.refresh_tokens: dict[str, dict[str, Any]] = {}

    def create_user(self, username: str, password: str, role: UserRole) -> str:
        uid = str(uuid.uuid4())
        self.users[username] = {
            "user_id": uid,
            "username": username,
            "password_hash": hash_password(password),
            "role": role,
            "is_active": True,
        }
        return uid

    def authenticate(self, username: str, password: str) -> dict[str, Any] | None:
        user = self.users.get(username)
        if not user or not user["is_active"]:
            return None
        if not verify_password(password, user["password_hash"]):
            return None
        return user

    def register_device(self, user_id: str, device_id: str, device_name: str, platform: str) -> dict[str, Any]:
        existing = self.devices.get(device_id)
        if existing and existing["revoked_at"] is not None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Device is revoked.")
        dev = {
            "device_id": device_id,
            "user_id": user_id,
            "device_name": device_name,
            "platform": platform,
            "revoked_at": None,
        }
        self.devices[device_id] = dev
        return dev

    def is_device_active(self, device_id: str) -> bool:
        dev = self.devices.get(device_id)
        return bool(dev and dev["revoked_at"] is None)

    def revoke_device(self, device_id: str) -> bool:
        dev = self.devices.get(device_id)
        if not dev:
            return False
        dev["revoked_at"] = datetime.now(timezone.utc)
        for rt in self.refresh_tokens.values():
            if rt["device_id"] == device_id and rt["revoked_at"] is None:
                rt["revoked_at"] = datetime.now(timezone.utc)
        return True

    def issue_refresh_token(self, user_id: str, device_id: str) -> str:
        raw = secrets.token_urlsafe(48)
        h = hash_refresh_token(raw)
        self.refresh_tokens[h] = {
            "user_id": user_id,
            "device_id": device_id,
            "expires_at": datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_DAYS),
            "rotated_at": None,
            "revoked_at": None,
        }
        return raw

    def rotate_refresh_token(self, raw_token: str, device_id: str) -> tuple[dict[str, Any], str]:
        h = hash_refresh_token(raw_token)
        rec = self.refresh_tokens.get(h)
        if not rec:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")
        if rec["rotated_at"] is not None:
            # Reuse detected: revoke all tokens for this device
            self.revoke_device(rec["device_id"])
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token reuse detected; device revoked.")
        if rec["revoked_at"] is not None or not self.is_device_active(device_id):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token or device revoked.")
        if rec["device_id"] != device_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Device mismatch.")
        if datetime.now(timezone.utc) > rec["expires_at"]:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired.")

        rec["rotated_at"] = datetime.now(timezone.utc)
        user = next((u for u in self.users.values() if u["user_id"] == rec["user_id"]), None)
        if not user or not user["is_active"]:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive.")
        new_raw = self.issue_refresh_token(rec["user_id"], device_id)
        return user, new_raw


class PostgresAuthStore:
    """PostgreSQL-backed persistent auth, device, and refresh-token store."""

    def __init__(self, dsn: str):
        self.dsn = dsn

    def _connect(self):
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def create_user(self, username: str, password: str, role: UserRole) -> str:
        uid = str(uuid.uuid4())
        with self._connect() as conn:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO users(user_id, username, password_hash, role) VALUES(%s, %s, %s, %s)",
                    (uid, username, hash_password(password), role.value),
                )
        return uid

    def authenticate(self, username: str, password: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT user_id::text, username, password_hash, role, is_active FROM users WHERE username=%s",
                (username,),
            ).fetchone()
        if not row or not row["is_active"]:
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        row["role"] = UserRole(row["role"])
        return row

    def register_device(self, user_id: str, device_id: str, device_name: str, platform: str) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.transaction():
                existing = conn.execute(
                    "SELECT device_id::text, revoked_at FROM devices WHERE device_id=%s",
                    (device_id,),
                ).fetchone()
                if existing and existing["revoked_at"] is not None:
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Device is revoked.")
                conn.execute(
                    """INSERT INTO devices(device_id, user_id, device_name, platform, last_seen_at)
                       VALUES(%s, %s, %s, %s, NOW())
                       ON CONFLICT (device_id) DO UPDATE SET
                         device_name=excluded.device_name, platform=excluded.platform, last_seen_at=NOW()""",
                    (device_id, user_id, device_name, platform),
                )
        return {"device_id": device_id, "user_id": user_id, "device_name": device_name, "platform": platform, "revoked_at": None}

    def is_device_active(self, device_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT revoked_at FROM devices WHERE device_id=%s", (device_id,)).fetchone()
        return bool(row and row["revoked_at"] is None)

    def revoke_device(self, device_id: str) -> bool:
        with self._connect() as conn:
            with conn.transaction():
                res = conn.execute(
                    "UPDATE devices SET revoked_at=NOW() WHERE device_id=%s RETURNING device_id",
                    (device_id,),
                ).fetchone()
                if not res:
                    return False
                conn.execute(
                    "UPDATE refresh_tokens SET revoked_at=NOW() WHERE device_id=%s AND revoked_at IS NULL",
                    (device_id,),
                )
        return True

    def issue_refresh_token(self, user_id: str, device_id: str) -> str:
        raw = secrets.token_urlsafe(48)
        h = hash_refresh_token(raw)
        tid = str(uuid.uuid4())
        exp = datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_DAYS)
        with self._connect() as conn:
            with conn.transaction():
                conn.execute(
                    """INSERT INTO refresh_tokens(token_id, user_id, device_id, token_hash, expires_at)
                       VALUES(%s, %s, %s, %s, %s)""",
                    (tid, user_id, device_id, h, exp),
                )
        return raw

    def rotate_refresh_token(self, raw_token: str, device_id: str) -> tuple[dict[str, Any], str]:
        h = hash_refresh_token(raw_token)
        with self._connect() as conn:
            with conn.transaction():
                rec = conn.execute(
                    """SELECT token_id::text, user_id::text, device_id::text, expires_at, rotated_at, revoked_at
                       FROM refresh_tokens WHERE token_hash=%s FOR UPDATE""",
                    (h,),
                ).fetchone()
                if not rec:
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")
                if rec["rotated_at"] is not None:
                    conn.execute("UPDATE devices SET revoked_at=NOW() WHERE device_id=%s", (rec["device_id"],))
                    conn.execute("UPDATE refresh_tokens SET revoked_at=NOW() WHERE device_id=%s AND revoked_at IS NULL", (rec["device_id"],))
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token reuse detected; device revoked.")
                if rec["revoked_at"] is not None:
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token or device revoked.")
                if rec["device_id"] != device_id:
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Device mismatch.")
                if datetime.now(timezone.utc) > rec["expires_at"]:
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired.")

                dev = conn.execute("SELECT revoked_at FROM devices WHERE device_id=%s", (device_id,)).fetchone()
                if not dev or dev["revoked_at"] is not None:
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Device is revoked.")

                user = conn.execute(
                    "SELECT user_id::text, username, role, is_active FROM users WHERE user_id=%s",
                    (rec["user_id"],),
                ).fetchone()
                if not user or not user["is_active"]:
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive.")

                conn.execute("UPDATE refresh_tokens SET rotated_at=NOW() WHERE token_id=%s", (rec["token_id"],))
                new_raw = secrets.token_urlsafe(48)
                new_h = hash_refresh_token(new_raw)
                conn.execute(
                    """INSERT INTO refresh_tokens(token_id, user_id, device_id, token_hash, expires_at)
                       VALUES(%s, %s, %s, %s, %s)""",
                    (str(uuid.uuid4()), rec["user_id"], device_id, new_h, datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_DAYS)),
                )
                user["role"] = UserRole(user["role"])
                return user, new_raw
