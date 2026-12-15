from __future__ import annotations

from datetime import date
from pathlib import Path

VALID_EVIDENCE_TYPES = {"GR", "CIRCULAR", "NOTIFICATION", "CORRIGENDUM"}
VALID_RECORD_STATUSES = {"ACTIVE", "SUPERSEDED", "WITHDRAWN"}
VALID_DOCUMENT_ROLES = {"ORIGINAL", "ANNEXURE", "CORRIGENDUM"}
VALID_RELATIONSHIP_TYPES = {"CREATED_BY", "MODIFIED_BY", "IMPLEMENTS", "CLARIFIES"}


def validate_evidence_type(evidence_type: str) -> str:
    if evidence_type not in VALID_EVIDENCE_TYPES:
        raise ValueError(f"Invalid evidence_type: {evidence_type}")
    return evidence_type


def validate_relationship_type(relationship_type: str) -> str:
    if relationship_type not in VALID_RELATIONSHIP_TYPES:
        raise ValueError(f"Invalid relationship_type: {relationship_type}")
    return relationship_type


def validate_document_role(document_role: str) -> str:
    if document_role not in VALID_DOCUMENT_ROLES:
        raise ValueError(f"Invalid document_role: {document_role}")
    return document_role


def validate_iso_date(value: str | None, field_name: str = "date") -> str | None:
    if value is None:
        return None
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO-8601 date for {field_name}: {value}") from exc
    return value


def validate_validity_range(validity_start: str | None, validity_end: str | None) -> None:
    s = validate_iso_date(validity_start, "validity_start")
    e = validate_iso_date(validity_end, "validity_end")
    if s and e and e < s:
        raise ValueError("validity_end cannot be earlier than validity_start.")


def validate_lifecycle_transition(current_status: str, new_status: str, superseded_by: str | None = None, evidence_id: str | None = None) -> None:
    if current_status not in VALID_RECORD_STATUSES or new_status not in VALID_RECORD_STATUSES:
        raise ValueError(f"Invalid lifecycle status: {current_status} -> {new_status}")
    if current_status in ("SUPERSEDED", "WITHDRAWN"):
        raise ValueError(f"Cannot transition from {current_status} to {new_status}.")
    if new_status == "SUPERSEDED":
        if not superseded_by or (evidence_id and superseded_by == evidence_id):
            raise ValueError("SUPERSEDED requires a valid non-self superseded_by evidence_id.")


def validate_sha256(sha256: str) -> str:
    if len(sha256) != 64 or any(c not in "0123456789abcdefABCDEF" for c in sha256):
        raise ValueError("Invalid SHA-256 hex digest.")
    return sha256.lower()


def validate_storage_relative_path(storage_relative_path: str) -> str:
    rel = Path(storage_relative_path)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("Path traversal is not allowed in storage_relative_path.")
    return storage_relative_path
