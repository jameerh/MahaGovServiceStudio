from __future__ import annotations
import json
from pathlib import Path
from .database import Database
from .validation import audit_document

class ServicesRepository:
    def __init__(self, database: Database): self.db=database
    def bootstrap(self, source: Path):
        if self.db.has_document(): return None
        if not source.exists(): raise FileNotFoundError(f"Bundled master JSON not found: {source}")
        document=json.loads(source.read_text(encoding="utf-8"))
        return self.db.import_document(document,source.name)
    def audit(self): return audit_document(self.db.load_document())
    def search(self, query="", kind=None): return self.db.list_records(kind,query)
    def dashboard(self):
        stats=self.db.stats(); audit=self.audit()
        return {"stats":stats,"audit":audit,"source":self.db.conn.execute("SELECT source_name,source_sha256,imported_at,schema_version FROM root_documents WHERE id=1").fetchone()}
