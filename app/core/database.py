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
            row = self.conn.execute("SELECT 1 FROM schema_migrations WHERE version=?",(SCHEMA_VERSION,)).fetchone()
            if not row:
                self.conn.execute("INSERT INTO schema_migrations VALUES(?,?)",(SCHEMA_VERSION,utc_now()))
            device = self.conn.execute("SELECT device_id FROM devices LIMIT 1").fetchone()
            if not device:
                did = str(uuid.uuid4())
                import platform
                self.conn.execute("INSERT INTO devices VALUES(?,?,?,?,?)",(did,platform.node() or "Windows Device",platform.system(),utc_now(),utc_now()))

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
            self.conn.execute("DELETE FROM records")
            for r in rows:
                payload = r["payload"]
                parent = r.get("department_id") or r.get("portal_id")
                searchable = " ".join([r["record_id"],r["name_en"],r["name_mr"],json.dumps(payload,ensure_ascii=False)]).casefold()
                self.conn.execute("""INSERT INTO records(kind,record_id,parent_id,name_en,name_mr,search_text,locator_json,payload_json,updated_at)
                  VALUES(?,?,?,?,?,?,?,?,?)""",(r["kind"],r["record_id"],parent,r["name_en"],r["name_mr"],searchable,
                  json.dumps(r["locator"]),json.dumps(payload,ensure_ascii=False),utc_now()))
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
        old_revisions={(r["kind"],r["record_id"]):r["revision"] for r in self.conn.execute("SELECT kind,record_id,revision FROM records")}
        revision_overrides=revision_overrides or {}
        self.conn.execute("DELETE FROM records")
        for r in flatten_records(doc):
            p=r["payload"]; search=" ".join([r["record_id"],r["name_en"],r["name_mr"],json.dumps(p,ensure_ascii=False)]).casefold()
            revision=revision_overrides.get((r["kind"],r["record_id"]),old_revisions.get((r["kind"],r["record_id"]),1))
            self.conn.execute("""INSERT INTO records(kind,record_id,parent_id,name_en,name_mr,search_text,locator_json,payload_json,revision,updated_at)
              VALUES(?,?,?,?,?,?,?,?,?,?)""",(r["kind"],r["record_id"],r.get("department_id") or r.get("portal_id"),r["name_en"],r["name_mr"],search,json.dumps(r["locator"]),json.dumps(p,ensure_ascii=False),revision,utc_now()))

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
