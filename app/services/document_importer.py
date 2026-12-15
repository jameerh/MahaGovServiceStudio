from __future__ import annotations

from pathlib import Path

from app.domain.gr_models import GRDocument
from app.repositories.gr_repository import GRRepository
from app.services.document_storage import DocumentStorage
from app.services.pdf_validator import PDFValidator
from app.services.sha256_service import SHA256Service


class DocumentImporter:
    """Safely validates, stores, and registers GR PDF documents."""

    def __init__(self, repo: GRRepository, storage: DocumentStorage):
        self.repo = repo
        self.storage = storage

    def import_pdf(
        self,
        evidence_id: str,
        source_path: Path,
        document_role: str = "ORIGINAL",
        max_bytes: int = PDFValidator.DEFAULT_MAX_BYTES,
    ) -> GRDocument:
        src = Path(source_path)
        meta = PDFValidator.validate(src, max_bytes=max_bytes)
        digest = SHA256Service.compute_file(src)
        rel_path = self.storage.store_atomic(src, expected_sha256=digest)
        try:
            return self.repo.attach_document(
                evidence_id=evidence_id,
                document_role=document_role,
                original_filename=src.name,
                storage_relative_path=rel_path,
                sha256=digest,
                mime_type=meta["mime_type"],
                file_size=meta["file_size"],
            )
        except Exception:
            self.storage.delete_unregistered_file(rel_path)
            raise
