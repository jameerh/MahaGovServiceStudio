from __future__ import annotations

from pathlib import Path


class PDFValidator:
    """Validates PDF extension, size, signature, and basic EOF structure."""

    DEFAULT_MAX_BYTES = 50 * 1024 * 1024  # 50 MB

    @classmethod
    def validate(cls, path: Path, max_bytes: int = DEFAULT_MAX_BYTES) -> dict:
        p = Path(path)
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"PDF file not found: {p}")
        if p.suffix.lower() != ".pdf":
            raise ValueError(f"Unsupported file extension: {p.suffix}")
        size = p.stat().st_size
        if size <= 0:
            raise ValueError("PDF file is empty.")
        if size > max_bytes:
            raise ValueError(f"PDF file exceeds maximum allowed size ({size} > {max_bytes} bytes).")
        with p.open("rb") as f:
            header = f.read(5)
            if header != b"%PDF-":
                raise ValueError("Invalid PDF signature (missing %PDF- header).")
            f.seek(max(0, size - 1024))
            tail = f.read(1024)
            if b"%%EOF" not in tail:
                raise ValueError("Invalid PDF structure (missing %%EOF marker).")
        return {"mime_type": "application/pdf", "file_size": size}
