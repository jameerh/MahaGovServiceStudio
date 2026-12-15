from __future__ import annotations

import hashlib
from pathlib import Path


class SHA256Service:
    """Calculates and verifies SHA-256 digests for local files."""

    CHUNK_SIZE = 65536

    @classmethod
    def compute_file(cls, path: Path) -> str:
        h = hashlib.sha256()
        with Path(path).open("rb") as f:
            while chunk := f.read(cls.CHUNK_SIZE):
                h.update(chunk)
        return h.hexdigest().lower()

    @classmethod
    def verify_file(cls, path: Path, expected_sha256: str) -> bool:
        return cls.compute_file(path) == expected_sha256.lower()
