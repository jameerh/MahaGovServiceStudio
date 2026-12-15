from __future__ import annotations

from app.domain.gr_models import GRDocument
from app.services.document_storage import DocumentStorage
from app.services.sha256_service import SHA256Service


class DocumentIntegrityChecker:
    """Detects missing, modified, or corrupted GR document files."""

    def __init__(self, storage: DocumentStorage):
        self.storage = storage

    def verify_document(self, doc: GRDocument) -> dict:
        try:
            path = self.storage.resolve_safe_path(doc.storage_relative_path)
        except ValueError as exc:
            return {"document_id": doc.document_id, "status": "INVALID_PATH", "detail": str(exc)}

        if not path.exists():
            return {"document_id": doc.document_id, "status": "MISSING", "detail": "File not found on disk."}

        actual_sha = SHA256Service.compute_file(path)
        if actual_sha != doc.sha256.lower():
            return {
                "document_id": doc.document_id,
                "status": "TAMPERED",
                "detail": f"SHA-256 mismatch (expected {doc.sha256}, got {actual_sha}).",
            }
        return {"document_id": doc.document_id, "status": "OK", "detail": "Verified"}
