from __future__ import annotations

import hashlib
import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status

from cloud.schemas import (
    SyncOperationEnvelope,
    SyncPullOperation,
    SyncPullResponse,
    SyncPushResultItem,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _payload_sha256(payload: dict[str, Any], entity_kind: str, entity_id: str, op_type: str) -> str:
    canonical = json.dumps(
        {"entity_kind": entity_kind, "entity_id": entity_id, "operation_type": op_type, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class SyncEngine:
    """Commit-ordered, idempotent, conflict-aware synchronization engine."""

    def __init__(self):
        # Simulates PostgreSQL row-level lock on sync_revision_counter(id=1) FOR UPDATE
        self._tx_lock = threading.Lock()
        self._next_revision = 1
        self.entities: dict[tuple[str, str], dict[str, Any]] = {}
        self.operations: list[dict[str, Any]] = []
        self.idempotency_index: dict[str, tuple[str, SyncPushResultItem]] = {}
        self.checkpoints: dict[str, int] = {}
        self.audit_events: list[dict[str, Any]] = []

    def _audit(self, event_type: str, entity_kind: str, entity_id: str, device_id: str, details: dict[str, Any]):
        self.audit_events.append({
            "event_id": str(uuid.uuid4()),
            "event_type": event_type,
            "entity_kind": entity_kind,
            "entity_id": entity_id,
            "device_id": device_id,
            "received_at": _utc_now(),
            "details": details,
        })

    def push(self, device_id: str, operations: list[SyncOperationEnvelope]) -> list[SyncPushResultItem]:
        results: list[SyncPushResultItem] = []
        for op in operations:
            res = self._apply_single(device_id, op)
            results.append(res)
        return results

    def _apply_single(self, device_id: str, op: SyncOperationEnvelope) -> SyncPushResultItem:
        p_hash = _payload_sha256(op.payload, op.entity_kind, op.entity_id, op.operation_type)

        with self._tx_lock:
            # 1. Idempotency check
            if op.idempotency_key in self.idempotency_index:
                stored_hash, stored_res = self.idempotency_index[op.idempotency_key]
                if stored_hash != p_hash:
                    self._audit("SYNC_PUSH_REJECTED_IDEMPOTENCY_MISMATCH", op.entity_kind, op.entity_id, device_id, {"idempotency_key": op.idempotency_key})
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Idempotency key '{op.idempotency_key}' reused with different payload.",
                    )
                return SyncPushResultItem(
                    operation_id=op.operation_id,
                    status="REPLAYED",
                    server_revision=stored_res.server_revision,
                    current_entity_revision=stored_res.current_entity_revision,
                    remote_payload=stored_res.remote_payload,
                    detail="Idempotent replay",
                )

            # 2. Optimistic concurrency check against authoritative entity revision
            key = (op.entity_kind, op.entity_id)
            existing = self.entities.get(key)
            current_rev = existing["server_revision"] if existing else 0

            if op.base_revision != current_rev:
                conflict_res = SyncPushResultItem(
                    operation_id=op.operation_id,
                    status="CONFLICT",
                    current_entity_revision=current_rev,
                    remote_payload=existing["payload"] if existing else None,
                    detail=f"Base revision {op.base_revision} != current server revision {current_rev}.",
                )
                self._audit("SYNC_PUSH_CONFLICT", op.entity_kind, op.entity_id, device_id, {"base_revision": op.base_revision, "server_revision": current_rev})
                self.idempotency_index[op.idempotency_key] = (p_hash, conflict_res)
                return conflict_res

            # 3. Allocate commit-ordered revision under lock
            rev = self._next_revision
            self._next_revision += 1
            now = _utc_now()
            deleted_at = now if op.operation_type == "DELETE" else None

            self.entities[key] = {
                "entity_kind": op.entity_kind,
                "entity_id": op.entity_id,
                "payload": op.payload,
                "server_revision": rev,
                "deleted_at": deleted_at,
                "updated_at": now,
            }
            self.operations.append({
                "operation_id": op.operation_id,
                "server_revision": rev,
                "device_id": device_id,
                "entity_kind": op.entity_kind,
                "entity_id": op.entity_id,
                "operation_type": op.operation_type,
                "payload": op.payload,
                "deleted_at": deleted_at,
                "created_at": now,
            })
            self._audit("SYNC_PUSH_APPLIED", op.entity_kind, op.entity_id, device_id, {"server_revision": rev, "operation_type": op.operation_type})

            applied_res = SyncPushResultItem(
                operation_id=op.operation_id,
                status="APPLIED",
                server_revision=rev,
                current_entity_revision=rev,
            )
            self.idempotency_index[op.idempotency_key] = (p_hash, applied_res)
            return applied_res

    def pull(self, cursor: int = 0, limit: int = 200) -> SyncPullResponse:
        with self._tx_lock:
            matching = [op for op in self.operations if op["server_revision"] > cursor]
            matching.sort(key=lambda x: x["server_revision"])
            page = matching[:limit]
            has_more = len(matching) > limit
            next_cursor = page[-1]["server_revision"] if page else cursor
            return SyncPullResponse(
                operations=[SyncPullOperation(**op) for op in page],
                next_cursor=next_cursor,
                has_more=has_more,
            )

    def ack(self, device_id: str, cursor: int) -> int:
        with self._tx_lock:
            prev = self.checkpoints.get(device_id, 0)
            new_val = max(prev, cursor)
            self.checkpoints[device_id] = new_val
            self._audit("SYNC_ACK", "device", device_id, device_id, {"last_acked_revision": new_val})
            return new_val
