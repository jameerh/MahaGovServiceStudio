-- MahaGov Services Studio v0.3.0 — PostgreSQL Initial Schema (V3-G1)

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS users (
    user_id UUID PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('VIEWER', 'EDITOR', 'REVIEWER', 'ADMIN')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS devices (
    device_id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    device_name TEXT NOT NULL,
    platform TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    revoked_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    token_id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    device_id UUID NOT NULL REFERENCES devices(device_id) ON DELETE CASCADE,
    token_hash CHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    rotated_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 1. records
CREATE TABLE IF NOT EXISTS records (
    kind TEXT NOT NULL,
    record_id TEXT NOT NULL,
    parent_id TEXT,
    name_en TEXT,
    name_mr TEXT,
    search_text TEXT NOT NULL,
    locator_json JSONB NOT NULL,
    payload_json JSONB NOT NULL,
    server_revision BIGINT NOT NULL DEFAULT 1,
    updated_by_device UUID REFERENCES devices(device_id),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (kind, record_id)
);
CREATE INDEX IF NOT EXISTS idx_pg_records_parent ON records(parent_id, kind);

-- 2. gr_evidence
CREATE TABLE IF NOT EXISTS gr_evidence (
    evidence_id UUID PRIMARY KEY,
    evidence_type TEXT NOT NULL CHECK (evidence_type IN ('GR', 'CIRCULAR', 'NOTIFICATION', 'CORRIGENDUM')),
    record_status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (record_status IN ('ACTIVE', 'SUPERSEDED', 'WITHDRAWN')),
    superseded_by UUID REFERENCES gr_evidence(evidence_id),
    server_revision BIGINT NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by UUID NOT NULL,
    CHECK (superseded_by IS NULL OR superseded_by != evidence_id),
    CHECK (record_status != 'SUPERSEDED' OR (superseded_by IS NOT NULL AND superseded_by != evidence_id))
);

-- 3. gr_metadata_revisions (immutable)
CREATE TABLE IF NOT EXISTS gr_metadata_revisions (
    revision_id UUID PRIMARY KEY,
    evidence_id UUID NOT NULL REFERENCES gr_evidence(evidence_id) ON DELETE RESTRICT,
    revision_no INTEGER NOT NULL CHECK (revision_no > 0),
    gr_number TEXT NOT NULL,
    issuing_department TEXT NOT NULL,
    issue_date DATE NOT NULL,
    validity_start DATE,
    validity_end DATE,
    source_url TEXT,
    change_reason TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    recorded_by UUID NOT NULL,
    UNIQUE (evidence_id, revision_no),
    CHECK (validity_start IS NULL OR validity_end IS NULL OR validity_end >= validity_start)
);
CREATE INDEX IF NOT EXISTS idx_pg_gr_meta_evidence ON gr_metadata_revisions(evidence_id, revision_no DESC);
CREATE INDEX IF NOT EXISTS idx_pg_gr_meta_number ON gr_metadata_revisions(gr_number);

-- 4. gr_documents (immutable)
CREATE TABLE IF NOT EXISTS gr_documents (
    document_id UUID PRIMARY KEY,
    evidence_id UUID NOT NULL REFERENCES gr_evidence(evidence_id) ON DELETE RESTRICT,
    document_role TEXT NOT NULL CHECK (document_role IN ('ORIGINAL', 'ANNEXURE', 'CORRIGENDUM')),
    original_filename TEXT NOT NULL,
    object_storage_key TEXT NOT NULL UNIQUE,
    sha256 CHAR(64) NOT NULL CHECK (length(sha256) = 64),
    mime_type TEXT NOT NULL,
    file_size BIGINT NOT NULL CHECK (file_size >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by UUID NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pg_gr_docs_evidence ON gr_documents(evidence_id);
CREATE INDEX IF NOT EXISTS idx_pg_gr_docs_sha256 ON gr_documents(sha256);

-- 5. service_gr_links
CREATE TABLE IF NOT EXISTS service_gr_links (
    link_id UUID PRIMARY KEY,
    evidence_id UUID NOT NULL REFERENCES gr_evidence(evidence_id) ON DELETE RESTRICT,
    service_kind TEXT NOT NULL DEFAULT 'service' CHECK (service_kind = 'service'),
    service_id TEXT NOT NULL,
    relationship_type TEXT NOT NULL CHECK (relationship_type IN ('CREATED_BY', 'MODIFIED_BY', 'IMPLEMENTS', 'CLARIFIES')),
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by UUID NOT NULL,
    FOREIGN KEY (service_kind, service_id) REFERENCES records(kind, record_id) ON DELETE RESTRICT,
    UNIQUE (evidence_id, service_kind, service_id, relationship_type)
);

-- 6. audit_events (append-only)
CREATE TABLE IF NOT EXISTS audit_events (
    event_id UUID PRIMARY KEY,
    event_type TEXT NOT NULL,
    entity_kind TEXT,
    entity_id TEXT,
    device_id UUID,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    details_json JSONB NOT NULL
);

-- 7. sync_operations (monotonic server_revision)
CREATE TABLE IF NOT EXISTS sync_operations (
    operation_id UUID PRIMARY KEY,
    server_revision BIGSERIAL UNIQUE NOT NULL,
    device_id UUID NOT NULL REFERENCES devices(device_id),
    entity_kind TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    operation_type TEXT NOT NULL,
    base_revision BIGINT NOT NULL,
    payload_json JSONB NOT NULL,
    idempotency_key UUID NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Immutability triggers
CREATE OR REPLACE FUNCTION prevent_mutation() RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Table % is immutable', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_pg_gr_revision_immutable ON gr_metadata_revisions;
CREATE TRIGGER trg_pg_gr_revision_immutable
BEFORE UPDATE OR DELETE ON gr_metadata_revisions
FOR EACH ROW EXECUTE FUNCTION prevent_mutation();

DROP TRIGGER IF EXISTS trg_pg_gr_document_immutable ON gr_documents;
CREATE TRIGGER trg_pg_gr_document_immutable
BEFORE UPDATE OR DELETE ON gr_documents
FOR EACH ROW EXECUTE FUNCTION prevent_mutation();

DROP TRIGGER IF EXISTS trg_pg_audit_immutable ON audit_events;
CREATE TRIGGER trg_pg_audit_immutable
BEFORE UPDATE OR DELETE ON audit_events
FOR EACH ROW EXECUTE FUNCTION prevent_mutation();
