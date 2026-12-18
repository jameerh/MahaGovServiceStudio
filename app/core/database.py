from __future__ import annotations
import json, sqlite3, uuid, hashlib, shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from .validation import flatten_records, audit_document
from .config import SCHEMA_VERSION

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=FULL")
        self._migrate()

    def close(self):
        self.conn.close()

    def _migrate(self):
        with self.conn:
            self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS root_documents(
              id INTEGER PRIMARY KEY CHECK(id=1), schema_version TEXT, source_name TEXT,
              source_sha256 TEXT NOT NULL, imported_at TEXT NOT NULL, document_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS records(
              kind TEXT NOT NULL, record_id TEXT NOT NULL, parent_id TEXT,
              name_en TEXT, name_mr TEXT, search_text TEXT NOT NULL,
              locator_json TEXT NOT NULL, payload_json TEXT NOT NULL,
              revision INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL,
              PRIMARY KEY(kind,record_id)
            );
            CREATE INDEX IF NOT EXISTS idx_records_search ON records(search_text);
            CREATE INDEX IF NOT EXISTS idx_records_parent ON records(parent_id,kind);
            CREATE TABLE IF NOT EXISTS audit_events(
              event_id TEXT PRIMARY KEY, event_type TEXT NOT NULL, entity_kind TEXT,
              entity_id TEXT, device_id TEXT, created_at TEXT NOT NULL,
              details_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS database_snapshots(
              snapshot_id TEXT PRIMARY KEY, path TEXT NOT NULL, created_at TEXT NOT NULL,
              sha256 TEXT, note TEXT
            );
            CREATE TABLE IF NOT EXISTS devices(
              device_id TEXT PRIMARY KEY, device_name TEXT NOT NULL, platform TEXT NOT NULL,
              created_at TEXT NOT NULL, last_seen_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sync_outbox(
              operation_id TEXT PRIMARY KEY, entity_kind TEXT NOT NULL, entity_id TEXT NOT NULL,
              operation_type TEXT NOT NULL, base_revision INTEGER NOT NULL,
              payload_json TEXT NOT NULL, created_at TEXT NOT NULL, sync_state TEXT NOT NULL DEFAULT 'PENDING'
            );
            CREATE TABLE IF NOT EXISTS sync_inbox(
              operation_id TEXT PRIMARY KEY, server_revision INTEGER, payload_json TEXT NOT NULL,
              received_at TEXT NOT NULL, processed_at TEXT
            );
            CREATE TABLE IF NOT EXISTS sync_conflicts(
              conflict_id TEXT PRIMARY KEY, operation_id TEXT NOT NULL, entity_kind TEXT NOT NULL,
              entity_id TEXT NOT NULL, local_payload_json TEXT NOT NULL,
              remote_payload_json TEXT NOT NULL, detected_at TEXT NOT NULL, resolution_state TEXT NOT NULL DEFAULT 'OPEN'
            );
            """)
            row = self.conn.execute("SELECT 1 FROM schema_migrations WHERE version=1").fetchone()
            if not row:
                self.conn.execute("INSERT INTO schema_migrations VALUES(?,?)",(1,utc_now()))
            device = self.conn.execute("SELECT device_id FROM devices LIMIT 1").fetchone()
            if not device:
                did = str(uuid.uuid4())
                import platform
                self.conn.execute("INSERT INTO devices VALUES(?,?,?,?,?)",(did,platform.node() or "Windows Device",platform.system(),utc_now(),utc_now()))

        migrations = {2: self._migrate_v2_gr_evidence, 3: self._migrate_v3_sync_state}
        for version in sorted(migrations):
            if version > SCHEMA_VERSION:
                continue
            applied = self.conn.execute("SELECT 1 FROM schema_migrations WHERE version=?", (version,)).fetchone()
            if not applied:
                with self.conn:
                    migrations[version]()
                    self.conn.execute("INSERT INTO schema_migrations VALUES(?,?)", (version, utc_now()))

    def _migrate_v2_gr_evidence(self):
        statements = [
            """CREATE TABLE IF NOT EXISTS gr_evidence (
              evidence_id   TEXT PRIMARY KEY,
              evidence_type TEXT NOT NULL CHECK(evidence_type IN ('GR','CIRCULAR','NOTIFICATION','CORRIGENDUM')),
              record_status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(record_status IN ('ACTIVE','SUPERSEDED','WITHDRAWN')),
              superseded_by TEXT REFERENCES gr_evidence(evidence_id),
              created_at    TEXT NOT NULL,
              created_by    TEXT NOT NULL,
              CHECK(superseded_by IS NULL OR superseded_by != evidence_id),
              CHECK(record_status != 'SUPERSEDED' OR (superseded_by IS NOT NULL AND superseded_by != evidence_id))
            )""",
            """CREATE TRIGGER IF NOT EXISTS trg_gr_evidence_lifecycle
            BEFORE UPDATE ON gr_evidence
            BEGIN
              SELECT CASE
                WHEN OLD.record_status IN ('SUPERSEDED', 'WITHDRAWN') AND NEW.record_status != OLD.record_status
                  THEN RAISE(ABORT, 'Cannot transition from SUPERSEDED or WITHDRAWN')
                WHEN NEW.evidence_id != OLD.evidence_id OR NEW.evidence_type != OLD.evidence_type OR NEW.created_at != OLD.created_at OR NEW.created_by != OLD.created_by
                  THEN RAISE(ABORT, 'GR evidence identity fields are immutable')
              END;
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_gr_evidence_no_delete
            BEFORE DELETE ON gr_evidence
            BEGIN
              SELECT RAISE(ABORT, 'GR evidence records cannot be deleted');
            END""",
            """CREATE TABLE IF NOT EXISTS gr_metadata_revisions (
              revision_id        TEXT PRIMARY KEY,
              evidence_id        TEXT NOT NULL REFERENCES gr_evidence(evidence_id) ON DELETE RESTRICT,
              revision_no        INTEGER NOT NULL CHECK(revision_no > 0),
              gr_number          TEXT NOT NULL,
              issuing_department TEXT NOT NULL,
              issue_date         TEXT NOT NULL,
              validity_start     TEXT,
              validity_end       TEXT,
              source_url         TEXT,
              change_reason      TEXT NOT NULL,
              recorded_at        TEXT NOT NULL,
              recorded_by        TEXT NOT NULL,
              UNIQUE(evidence_id, revision_no),
              CHECK(validity_start IS NULL OR validity_end IS NULL OR validity_end >= validity_start)
            )""",
            "CREATE INDEX IF NOT EXISTS idx_gr_meta_evidence ON gr_metadata_revisions(evidence_id, revision_no DESC)",
            "CREATE INDEX IF NOT EXISTS idx_gr_meta_number ON gr_metadata_revisions(gr_number)",
            """CREATE TRIGGER IF NOT EXISTS trg_gr_revision_no_update
            BEFORE UPDATE ON gr_metadata_revisions
            BEGIN
              SELECT RAISE(ABORT, 'GR metadata revisions are immutable');
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_gr_revision_no_delete
            BEFORE DELETE ON gr_metadata_revisions
            BEGIN
              SELECT RAISE(ABORT, 'GR metadata revisions cannot be deleted');
            END""",
            """CREATE TABLE IF NOT EXISTS gr_documents (
              document_id           TEXT PRIMARY KEY,
              evidence_id           TEXT NOT NULL REFERENCES gr_evidence(evidence_id) ON DELETE RESTRICT,
              document_role         TEXT NOT NULL CHECK(document_role IN ('ORIGINAL','ANNEXURE','CORRIGENDUM')),
              original_filename     TEXT NOT NULL,
              storage_relative_path TEXT NOT NULL UNIQUE,
              sha256                TEXT NOT NULL CHECK(length(sha256) = 64),
              mime_type             TEXT NOT NULL,
              file_size             INTEGER NOT NULL CHECK(file_size >= 0),
              created_at            TEXT NOT NULL,
              created_by            TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_gr_docs_evidence ON gr_documents(evidence_id)",
            "CREATE INDEX IF NOT EXISTS idx_gr_docs_sha256 ON gr_documents(sha256)",
            """CREATE TRIGGER IF NOT EXISTS trg_gr_document_no_update
            BEFORE UPDATE ON gr_documents
            BEGIN
              SELECT RAISE(ABORT, 'GR documents are immutable');
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_gr_document_no_delete
            BEFORE DELETE ON gr_documents
            BEGIN
              SELECT RAISE(ABORT, 'GR documents cannot be deleted');
            END""",
            """CREATE TABLE IF NOT EXISTS service_gr_links (
              link_id           TEXT PRIMARY KEY,
              evidence_id       TEXT NOT NULL REFERENCES gr_evidence(evidence_id) ON DELETE RESTRICT,
              service_kind      TEXT NOT NULL DEFAULT 'service' CHECK(service_kind = 'service'),
              service_id        TEXT NOT NULL,
              relationship_type TEXT NOT NULL CHECK(relationship_type IN ('CREATED_BY','MODIFIED_BY','IMPLEMENTS','CLARIFIES')),
              notes             TEXT,
              created_at        TEXT NOT NULL,
              created_by        TEXT NOT NULL,
              FOREIGN KEY(service_kind, service_id) REFERENCES records(kind, record_id) ON DELETE RESTRICT,
              UNIQUE(evidence_id, service_kind, service_id, relationship_type)
            )""",
            "CREATE INDEX IF NOT EXISTS idx_sgl_service ON service_gr_links(service_kind, service_id)",
            "CREATE INDEX IF NOT EXISTS idx_sgl_evidence ON service_gr_links(evidence_id)",
        ]
        for stmt in statements:
            self.conn.execute(stmt)

    def _migrate_v3_sync_state(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS sync_state (
              id INTEGER PRIMARY KEY CHECK(id = 1),
              pull_cursor INTEGER NOT NULL DEFAULT 0,
              last_sync_at TEXT,
              last_error TEXT
            )
        """)
        self.conn.execute("INSERT OR IGNORE INTO sync_state(id, pull_cursor) VALUES(1, 0)")

    @property
    def device_id(self) -> str:
        return self.conn.execute("SELECT device_id FROM devices LIMIT 1").fetchone()["device_id"]

    def has_document(self) -> bool:
        return self.conn.execute("SELECT 1 FROM root_documents WHERE id=1").fetchone() is not None

    def import_document(self, document: dict[str,Any], source_name: str = "import.json") -> dict:
        audit = audit_document(document)
        if not audit["valid"]:
            raise ValueError("Document contains critical structural errors; import rejected.")
        raw = json.dumps(document,ensure_ascii=False,separators=(",",":"))
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        rows = flatten_records(document)
        with self.conn:
            self.conn.execute("""INSERT INTO root_documents(id,schema_version,source_name,source_sha256,imported_at,document_json)
              VALUES(1,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET schema_version=excluded.schema_version,
              source_name=excluded.source_name,source_sha256=excluded.source_sha256,
              imported_at=excluded.imported_at,document_json=excluded.document_json""",
              (str(document.get("schema_version","")),source_name,digest,utc_now(),raw))
            self._upsert_records(rows, preserve_revisions=False)
            self._audit("IMPORT","root","1",{"source":source_name,"sha256":digest,"indexed_records":len(rows)})
        return {"indexed_records":len(rows),"audit":audit,"sha256":digest}

    def load_document(self) -> dict[str,Any]:
        row=self.conn.execute("SELECT document_json FROM root_documents WHERE id=1").fetchone()
        if not row: raise RuntimeError("No master dataset imported.")
        return json.loads(row["document_json"])

    def list_records(self, kind: str | None=None, query: str="") -> list[sqlite3.Row]:
        sql="SELECT * FROM records WHERE 1=1"; args=[]
        if kind:
            sql+=" AND kind=?"; args.append(kind)
        if query.strip():
            terms=[t for t in query.casefold().split() if t]
            for term in terms:
                sql+=" AND search_text LIKE ?"; args.append(f"%{term}%")
        sql+=" ORDER BY name_en COLLATE NOCASE LIMIT 3000"
        return self.conn.execute(sql,args).fetchall()

    def get_record(self, kind: str, record_id: str):
        return self.conn.execute("SELECT * FROM records WHERE kind=? AND record_id=?",(kind,record_id)).fetchone()

    def update_service(self, service_id: str, payload: dict[str,Any]) -> None:
        if not payload.get("service_id") or payload["service_id"] != service_id:
            raise ValueError("service_id is immutable in this editor.")
        doc=self.load_document()
        row=self.get_record("service",service_id)
        if not row: raise KeyError(service_id)
        locator=json.loads(row["locator_json"])
        target=doc
        for part in locator[:-1]: target=target[part]
        target[locator[-1]]=payload
        audit=audit_document(doc)
        if not audit["valid"]: raise ValueError("Edit introduces critical structural errors.")
        raw=json.dumps(doc,ensure_ascii=False,separators=(",",":"))
        digest=hashlib.sha256(raw.encode()).hexdigest()
        with self.conn:
            self.conn.execute("UPDATE root_documents SET document_json=?,source_sha256=?,imported_at=? WHERE id=1",(raw,digest,utc_now()))
            self._rebuild_records(doc, revision_overrides={("service", service_id): int(row["revision"]) + 1})
            self._audit("UPDATE","service",service_id,{"revision":int(row["revision"])+1})
            self.conn.execute("""INSERT INTO sync_outbox(operation_id,entity_kind,entity_id,operation_type,base_revision,payload_json,created_at)
              VALUES(?,?,?,?,?,?,?)""",(str(uuid.uuid4()),"service",service_id,"UPSERT",int(row["revision"]),json.dumps(payload,ensure_ascii=False),utc_now()))

    def _rebuild_records(self,doc,revision_overrides=None):
        self._upsert_records(flatten_records(doc), preserve_revisions=True, revision_overrides=revision_overrides)

    def _upsert_records(self, rows, preserve_revisions: bool = True, revision_overrides=None):
        old_revisions={(r["kind"],r["record_id"]):r["revision"] for r in self.conn.execute("SELECT kind,record_id,revision FROM records")}
        revision_overrides=revision_overrides or {}
        incoming_keys = set()
        now = utc_now()
        for r in rows:
            key = (r["kind"], r["record_id"])
            incoming_keys.add(key)
            p = r["payload"]
            parent = r.get("department_id") or r.get("portal_id")
            search = " ".join([r["record_id"], r["name_en"], r["name_mr"], json.dumps(p, ensure_ascii=False)]).casefold()
            revision = revision_overrides.get(key, old_revisions.get(key, 1) if preserve_revisions else 1)
            self.conn.execute("""INSERT INTO records(kind,record_id,parent_id,name_en,name_mr,search_text,locator_json,payload_json,revision,updated_at)
              VALUES(?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(kind,record_id) DO UPDATE SET
                parent_id=excluded.parent_id, name_en=excluded.name_en, name_mr=excluded.name_mr,
                search_text=excluded.search_text, locator_json=excluded.locator_json,
                payload_json=excluded.payload_json, revision=excluded.revision, updated_at=excluded.updated_at""",
              (r["kind"], r["record_id"], parent, r["name_en"], r["name_mr"], search,
               json.dumps(r["locator"]), json.dumps(p, ensure_ascii=False), revision, now))
        linked_keys = {
            (r["service_kind"], r["service_id"])
            for r in self.conn.execute("SELECT DISTINCT service_kind, service_id FROM service_gr_links")
        }
        for key in set(old_revisions.keys()) - incoming_keys:
            if key in linked_keys:
                self._audit("REIMPORT_LINKED_RECORD_RETAINED", key[0], key[1], {"reason": "Referenced by service_gr_links"})
            else:
                self.conn.execute("DELETE FROM records WHERE kind=? AND record_id=?", key)

    def export_document(self,path:Path):
        doc=self.load_document()
        path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
        tmp=path.with_suffix(path.suffix+".tmp")
        tmp.write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf-8")
        tmp.replace(path)
        self._audit("EXPORT","root","1",{"path":str(path)})

    def backup(self, destination:Path) -> dict:
        destination=Path(destination); destination.parent.mkdir(parents=True,exist_ok=True)
        self.conn.execute("PRAGMA wal_checkpoint(FULL)")
        target=sqlite3.connect(destination)
        try: self.conn.backup(target)
        finally: target.close()
        digest=hashlib.sha256(destination.read_bytes()).hexdigest()
        sid=str(uuid.uuid4())
        with self.conn:
            self.conn.execute("INSERT INTO database_snapshots VALUES(?,?,?,?,?)",(sid,str(destination),utc_now(),digest,"User-created backup"))
            self._audit("BACKUP","database",sid,{"path":str(destination),"sha256":digest})
        return {"snapshot_id":sid,"sha256":digest,"path":str(destination)}

    def integrity_check(self) -> str:
        return self.conn.execute("PRAGMA integrity_check").fetchone()[0]

    def _audit(self,event_type,kind,eid,details):
        self.conn.execute("INSERT INTO audit_events VALUES(?,?,?,?,?,?,?)",
          (str(uuid.uuid4()),event_type,kind,eid,self.device_id,utc_now(),json.dumps(details,ensure_ascii=False)))

    def stats(self):
        counts={r["kind"]:r["n"] for r in self.conn.execute("SELECT kind,COUNT(*) n FROM records GROUP BY kind")}
        return {"counts":counts,"integrity":self.integrity_check(),"events":self.conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]}

    def _enqueue_outbox(self, entity_kind: str, entity_id: str, operation_type: str, base_revision: int, payload: dict[str, Any]):
        self.conn.execute(
            """INSERT INTO sync_outbox(operation_id,entity_kind,entity_id,operation_type,base_revision,payload_json,created_at)
               VALUES(?,?,?,?,?,?,?)""",
            (str(uuid.uuid4()), entity_kind, entity_id, operation_type, base_revision, json.dumps(payload, ensure_ascii=False), utc_now()),
        )

    def create_gr_evidence(self, evidence_type: str, evidence_id: str | None = None) -> str:
        eid = evidence_id or str(uuid.uuid4())
        now = utc_now()
        actor = self.device_id
        with self.conn:
            self.conn.execute(
                "INSERT INTO gr_evidence(evidence_id,evidence_type,record_status,created_at,created_by) VALUES(?,?,?,?,?)",
                (eid, evidence_type, "ACTIVE", now, actor),
            )
            self._audit("GR_EVIDENCE_CREATED", "gr_evidence", eid, {"evidence_type": evidence_type})
            self._enqueue_outbox("gr_evidence", eid, "CREATE", 0, {"evidence_id": eid, "evidence_type": evidence_type})
        return eid

    def add_gr_metadata_revision(
        self,
        evidence_id: str,
        revision_no: int,
        gr_number: str,
        issuing_department: str,
        issue_date: str,
        change_reason: str,
        validity_start: str | None = None,
        validity_end: str | None = None,
        source_url: str | None = None,
    ) -> str:
        rid = str(uuid.uuid4())
        now = utc_now()
        actor = self.device_id
        payload = {
            "revision_id": rid,
            "evidence_id": evidence_id,
            "revision_no": revision_no,
            "gr_number": gr_number,
            "issuing_department": issuing_department,
            "issue_date": issue_date,
            "validity_start": validity_start,
            "validity_end": validity_end,
            "source_url": source_url,
            "change_reason": change_reason,
        }
        with self.conn:
            self.conn.execute(
                """INSERT INTO gr_metadata_revisions(
                     revision_id,evidence_id,revision_no,gr_number,issuing_department,
                     issue_date,validity_start,validity_end,source_url,change_reason,recorded_at,recorded_by
                   ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (rid, evidence_id, revision_no, gr_number, issuing_department, issue_date,
                 validity_start, validity_end, source_url, change_reason, now, actor),
            )
            self._audit("GR_METADATA_REVISION_CREATED", "gr_metadata_revisions", rid, payload)
            self._enqueue_outbox("gr_metadata_revisions", rid, "CREATE", revision_no - 1, payload)
        return rid

    def attach_gr_document(
        self,
        evidence_id: str,
        document_role: str,
        original_filename: str,
        storage_relative_path: str,
        sha256: str,
        mime_type: str,
        file_size: int,
    ) -> str:
        if len(sha256) != 64 or any(c not in "0123456789abcdefABCDEF" for c in sha256):
            raise ValueError("Invalid SHA-256 hex digest.")
        rel = Path(storage_relative_path)
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError("Path traversal is not allowed in storage_relative_path.")
        did = str(uuid.uuid4())
        now = utc_now()
        actor = self.device_id
        payload = {
            "document_id": did,
            "evidence_id": evidence_id,
            "document_role": document_role,
            "original_filename": original_filename,
            "storage_relative_path": storage_relative_path,
            "sha256": sha256.lower(),
            "mime_type": mime_type,
            "file_size": file_size,
        }
        with self.conn:
            self.conn.execute(
                """INSERT INTO gr_documents(
                     document_id,evidence_id,document_role,original_filename,
                     storage_relative_path,sha256,mime_type,file_size,created_at,created_by
                   ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (did, evidence_id, document_role, original_filename, storage_relative_path,
                 sha256.lower(), mime_type, file_size, now, actor),
            )
            self._audit("GR_DOCUMENT_ATTACHED", "gr_documents", did, payload)
            self._enqueue_outbox("gr_documents", did, "CREATE", 0, payload)
        return did

    def link_service_gr(self, evidence_id: str, service_id: str, relationship_type: str, notes: str = "") -> str:
        lid = str(uuid.uuid4())
        now = utc_now()
        actor = self.device_id
        payload = {
            "link_id": lid,
            "evidence_id": evidence_id,
            "service_kind": "service",
            "service_id": service_id,
            "relationship_type": relationship_type,
            "notes": notes,
        }
        with self.conn:
            self.conn.execute(
                """INSERT INTO service_gr_links(link_id,evidence_id,service_kind,service_id,relationship_type,notes,created_at,created_by)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (lid, evidence_id, "service", service_id, relationship_type, notes, now, actor),
            )
            self._audit("GR_SERVICE_LINK_CREATED", "service_gr_links", lid, payload)
            self._enqueue_outbox("service_gr_links", lid, "CREATE", 0, payload)
        return lid

    def supersede_gr_evidence(self, evidence_id: str, superseded_by: str) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE gr_evidence SET record_status='SUPERSEDED', superseded_by=? WHERE evidence_id=?",
                (superseded_by, evidence_id),
            )
            self._audit("GR_EVIDENCE_SUPERSEDED", "gr_evidence", evidence_id, {"superseded_by": superseded_by})
            self._enqueue_outbox("gr_evidence", evidence_id, "UPSERT", 1, {"record_status": "SUPERSEDED", "superseded_by": superseded_by})
