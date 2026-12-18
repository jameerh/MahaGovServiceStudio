from __future__ import annotations

import json
import uuid
from typing import Any, Protocol

import httpx

from app.core.database import Database, utc_now


class SyncTransport(Protocol):
    def request(self, method: str, path: str, json_body: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
        ...


class HttpxSyncTransport:
    def __init__(self, base_url: str, client: Any | None = None, timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self._client = client
        self.timeout = timeout

    def request(self, method: str, path: str, json_body: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
        if self._client is not None:
            resp = self._client.request(method, path, json=json_body, headers=headers)
        else:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as c:
                resp = c.request(method, path, json=json_body, headers=headers)
        try:
            data = resp.json()
        except Exception:
            data = {"detail": resp.text}
        return resp.status_code, data


class CloudSyncClient:
    """Offline-first Windows synchronization client using SQLite outbox/inbox/conflicts."""

    def __init__(self, db: Database, transport: SyncTransport):
        self.db = db
        self.transport = transport
        self.access_token: str | None = None
        self.refresh_token: str | None = None

    def login(self, username: str, password: str) -> dict:
        code, data = self.transport.request(
            "POST",
            "/api/v1/auth/login",
            json_body={
                "username": username,
                "password": password,
                "device_id": self.db.device_id,
                "device_name": "Windows Desktop",
                "platform": "Windows",
            },
        )
        if code != 200:
            raise PermissionError(data.get("detail", "Login failed"))
        self.access_token = data["access_token"]
        self.refresh_token = data["refresh_token"]
        return data

    def refresh_tokens(self) -> dict:
        if not self.refresh_token:
            raise PermissionError("No refresh token available.")
        code, data = self.transport.request(
            "POST",
            "/api/v1/auth/refresh",
            json_body={"refresh_token": self.refresh_token, "device_id": self.db.device_id},
        )
        if code != 200:
            self.access_token = None
            self.refresh_token = None
            raise PermissionError(data.get("detail", "Token refresh failed"))
        self.access_token = data["access_token"]
        self.refresh_token = data["refresh_token"]
        return data

    def _auth_request(self, method: str, path: str, json_body: dict | None = None) -> tuple[int, dict]:
        if not self.access_token:
            raise PermissionError("Not authenticated.")
        headers = {"Authorization": f"Bearer {self.access_token}"}
        code, data = self.transport.request(method, path, json_body=json_body, headers=headers)
        if code == 401 and self.refresh_token:
            self.refresh_tokens()
            headers = {"Authorization": f"Bearer {self.access_token}"}
            code, data = self.transport.request(method, path, json_body=json_body, headers=headers)
        return code, data

    def push_pending(self, batch_size: int = 50) -> dict[str, int]:
        rows = self.db.conn.execute(
            "SELECT * FROM sync_outbox WHERE sync_state='PENDING' ORDER BY created_at ASC LIMIT ?",
            (batch_size,),
        ).fetchall()
        if not rows:
            return {"pushed": 0, "synced": 0, "conflicts": 0}

        envelopes = [
            {
                "operation_id": r["operation_id"],
                "entity_kind": r["entity_kind"],
                "entity_id": r["entity_id"],
                "operation_type": r["operation_type"],
                "base_revision": int(r["base_revision"]),
                "payload": json.loads(r["payload_json"]),
                "idempotency_key": r["operation_id"],
            }
            for r in rows
        ]
        code, data = self._auth_request("POST", "/api/v1/sync/push", json_body={"operations": envelopes})
        if code != 200:
            raise RuntimeError(data.get("detail", f"Push failed with HTTP {code}"))

        synced = 0
        conflicts = 0
        row_map = {r["operation_id"]: r for r in rows}
        with self.db.conn:
            for res in data.get("results", []):
                op_id = res["operation_id"]
                st = res["status"]
                if st in ("APPLIED", "REPLAYED"):
                    self.db.conn.execute(
                        "UPDATE sync_outbox SET sync_state='SYNCED' WHERE operation_id=?",
                        (op_id,),
                    )
                    if res.get("server_revision") is not None:
                        r = row_map[op_id]
                        self.db.conn.execute(
                            "UPDATE records SET revision=? WHERE kind=? AND record_id=?",
                            (int(res["server_revision"]), r["entity_kind"], r["entity_id"]),
                        )
                    synced += 1
                elif st == "CONFLICT":
                    r = row_map[op_id]
                    self.db.conn.execute(
                        "UPDATE sync_outbox SET sync_state='CONFLICT' WHERE operation_id=?",
                        (op_id,),
                    )
                    self.db.conn.execute(
                        """INSERT OR IGNORE INTO sync_conflicts(
                             conflict_id,operation_id,entity_kind,entity_id,
                             local_payload_json,remote_payload_json,detected_at,resolution_state
                           ) VALUES(?,?,?,?,?,?,?,'OPEN')""",
                        (
                            str(uuid.uuid4()),
                            op_id,
                            r["entity_kind"],
                            r["entity_id"],
                            r["payload_json"],
                            json.dumps(res.get("remote_payload") or {}, ensure_ascii=False),
                            utc_now(),
                        ),
                    )
                    conflicts += 1
        return {"pushed": len(rows), "synced": synced, "conflicts": conflicts}

    def pull_and_apply(self, limit: int = 200) -> dict[str, int]:
        state = self.db.conn.execute("SELECT pull_cursor FROM sync_state WHERE id=1").fetchone()
        cursor = int(state["pull_cursor"]) if state else 0
        total_applied = 0

        while True:
            code, data = self._auth_request("GET", f"/api/v1/sync/pull?cursor={cursor}&limit={limit}")
            if code != 200:
                raise RuntimeError(data.get("detail", f"Pull failed with HTTP {code}"))
            ops = data.get("operations", [])
            if not ops:
                break

            with self.db.conn:
                for op in ops:
                    op_id = op["operation_id"]
                    already = self.db.conn.execute(
                        "SELECT processed_at FROM sync_inbox WHERE operation_id=?", (op_id,)
                    ).fetchone()
                    if already and already["processed_at"]:
                        continue
                    self.db.conn.execute(
                        """INSERT OR IGNORE INTO sync_inbox(operation_id,server_revision,payload_json,received_at)
                           VALUES(?,?,?,?)""",
                        (op_id, int(op["server_revision"]), json.dumps(op, ensure_ascii=False), utc_now()),
                    )
                    if op["operation_type"] == "DELETE":
                        self.db.conn.execute(
                            "DELETE FROM records WHERE kind=? AND record_id=?",
                            (op["entity_kind"], op["entity_id"]),
                        )
                    else:
                        payload = op.get("payload") or {}
                        name_en = str(payload.get("service_name_en", payload.get("name_en", op["entity_id"])))
                        name_mr = str(payload.get("service_name_mr", payload.get("name_mr", "")))
                        search = f"{op['entity_id']} {name_en} {name_mr}".casefold()
                        self.db.conn.execute(
                            """INSERT INTO records(kind,record_id,parent_id,name_en,name_mr,search_text,locator_json,payload_json,revision,updated_at)
                               VALUES(?,?,?,?,?,?,?,?,?,?)
                               ON CONFLICT(kind,record_id) DO UPDATE SET
                                 name_en=excluded.name_en, name_mr=excluded.name_mr,
                                 search_text=excluded.search_text, payload_json=excluded.payload_json,
                                 revision=excluded.revision, updated_at=excluded.updated_at""",
                            (
                                op["entity_kind"],
                                op["entity_id"],
                                None,
                                name_en,
                                name_mr,
                                search,
                                "[]",
                                json.dumps(payload, ensure_ascii=False),
                                int(op["server_revision"]),
                                utc_now(),
                            ),
                        )
                    self.db.conn.execute(
                        "UPDATE sync_inbox SET processed_at=? WHERE operation_id=?",
                        (utc_now(), op_id),
                    )
                    total_applied += 1

                cursor = int(data["next_cursor"])
                self.db.conn.execute(
                    "UPDATE sync_state SET pull_cursor=?, last_sync_at=?, last_error=NULL WHERE id=1",
                    (cursor, utc_now()),
                )

            # Ack only after local SQLite commit
            self._auth_request("POST", "/api/v1/sync/ack", json_body={"cursor": cursor})
            if not data.get("has_more"):
                break

        return {"applied": total_applied, "cursor": cursor}

    def resolve_conflict(self, conflict_id: str, resolution: str, base_revision: int = 0) -> None:
        if resolution not in ("RESOLVED_LOCAL", "RESOLVED_REMOTE"):
            raise ValueError(f"Invalid resolution: {resolution}")
        row = self.db.conn.execute("SELECT * FROM sync_conflicts WHERE conflict_id=?", (conflict_id,)).fetchone()
        if not row:
            raise KeyError(conflict_id)
        with self.db.conn:
            if resolution == "RESOLVED_REMOTE":
                payload = json.loads(row["remote_payload_json"])
                self.db.conn.execute(
                    "UPDATE records SET payload_json=?, updated_at=? WHERE kind=? AND record_id=?",
                    (json.dumps(payload, ensure_ascii=False), utc_now(), row["entity_kind"], row["entity_id"]),
                )
            else:
                self.db._enqueue_outbox(
                    row["entity_kind"],
                    row["entity_id"],
                    "UPSERT",
                    base_revision,
                    json.loads(row["local_payload_json"]),
                )
            self.db.conn.execute(
                "UPDATE sync_conflicts SET resolution_state=? WHERE conflict_id=?",
                (resolution, conflict_id),
            )
            self.db._audit("SYNC_CONFLICT_RESOLVED", row["entity_kind"], row["entity_id"], {"conflict_id": conflict_id, "resolution": resolution})

    def sync_now(self) -> dict[str, Any]:
        pushed = 0
        synced = 0
        conflicts = 0
        while True:
            res = self.push_pending(batch_size=50)
            pushed += res["pushed"]
            synced += res["synced"]
            conflicts += res["conflicts"]
            if res["pushed"] < 50:
                break
        pulled = self.pull_and_apply()
        with self.db.conn:
            self.db.conn.execute("UPDATE sync_state SET last_sync_at=?, last_error=NULL WHERE id=1", (utc_now(),))
        return {"pushed": pushed, "synced": synced, "conflicts": conflicts, "pulled": pulled["applied"], "cursor": pulled["cursor"]}
