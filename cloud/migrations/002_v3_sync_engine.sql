-- MahaGov Services Studio v0.3.0 — Sync Engine & Commit-Ordered Revisions (V3-G2)

CREATE TABLE IF NOT EXISTS sync_revision_counter (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    next_revision BIGINT NOT NULL DEFAULT 1
);
INSERT INTO sync_revision_counter(id, next_revision) VALUES (1, 1) ON CONFLICT (id) DO NOTHING;

-- Replace BIGSERIAL with commit-ordered BIGINT allocated under row lock
ALTER TABLE sync_operations ALTER COLUMN server_revision DROP DEFAULT;
ALTER TABLE sync_operations ADD COLUMN IF NOT EXISTS payload_sha256 CHAR(64);
ALTER TABLE sync_operations ADD COLUMN IF NOT EXISTS response_json JSONB;

-- Tombstone support for offline delete propagation
ALTER TABLE records ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;

-- Per-device durable sync checkpoints
CREATE TABLE IF NOT EXISTS device_sync_checkpoints (
    device_id UUID PRIMARY KEY REFERENCES devices(device_id) ON DELETE CASCADE,
    last_acked_revision BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
