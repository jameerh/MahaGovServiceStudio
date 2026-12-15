from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from app.core.config import user_data_dir
from app.services.sha256_service import SHA256Service


class DocumentStorage:
    """Managed local document storage with UUID filenames and path-traversal protection."""

    def __init__(self, base_dir: Path | None = None):
        self.base_dir = (Path(base_dir) if base_dir else user_data_dir() / "gr_documents").resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def resolve_safe_path(self, relative_path: str) -> Path:
        rel = Path(relative_path)
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError(f"Path traversal rejected: {relative_path}")
        candidate = self.base_dir / rel
        if candidate.is_symlink():
            raise ValueError(f"Symbolic link rejected: {relative_path}")
        resolved = candidate.resolve()
        try:
            resolved.relative_to(self.base_dir)
        except ValueError as exc:
            raise ValueError(f"Path escapes managed storage: {relative_path}") from exc
        return resolved

    def store_atomic(self, source_path: Path, expected_sha256: str) -> str:
        src = Path(source_path)
        rel_name = f"{uuid.uuid4()}.pdf"
        target = self.resolve_safe_path(rel_name)
        if target.exists():
            raise FileExistsError(f"Target document already exists: {rel_name}")
        tmp = target.with_suffix(".pdf.tmp")
        try:
            shutil.copyfile(src, tmp)
            if not SHA256Service.verify_file(tmp, expected_sha256):
                raise ValueError("Post-copy SHA-256 verification failed.")
            tmp.replace(target)
        except Exception:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
            raise
        return rel_name

    def delete_unregistered_file(self, relative_path: str) -> None:
        target = self.resolve_safe_path(relative_path)
        if target.exists():
            target.unlink(missing_ok=True)
