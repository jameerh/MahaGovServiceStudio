# Future multi-device synchronization contract

This release creates local outbox records for service edits but intentionally does not connect to a server.

## Required operation envelope

```json
{
  "operation_id": "UUID generated once by client",
  "device_id": "stable installation UUID",
  "entity_type": "service",
  "entity_id": "stable service ID",
  "operation": "UPSERT",
  "base_revision": 4,
  "client_timestamp": "UTC ISO-8601",
  "schema_version": "1",
  "payload": {},
  "idempotency_key": "same value as operation_id"
}
```

## Server rules

1. Authenticate the device/user; authorize entity and field changes.
2. Deduplicate by `operation_id` / idempotency key.
3. Compare `base_revision` with the current server revision.
4. If equal, validate payload, append audit event, commit and return new server revision.
5. If unequal, return a conflict object. Do not silently overwrite.
6. Return server changes since the client's last acknowledged cursor.
7. Client stores changes in its inbox and applies them transactionally.
8. Client acknowledges only after local commit.

## Conflict policies

- Text translation: optional reviewer-assisted merge.
- Official fee, eligibility, GR number, application window, legal deadline: reject automatic merge; require reviewer.
- Source URL: preserve both candidate URLs and request verification.
- Deletion: tombstone with reason, actor and timestamp; never hard-delete before retention policy allows.
- Dataset release: publish immutable versioned snapshots with checksum/signature.

## Suggested API surface (future)

- `POST /api/v1/sync/push`
- `GET /api/v1/sync/pull?cursor=...`
- `POST /api/v1/sync/ack`
- `GET /api/v1/datasets/{release_id}`
- `POST /api/v1/review/submissions`
- `GET /api/v1/health`

All endpoints require TLS. Admin/reviewer endpoints require stronger authorization and audit logging.
