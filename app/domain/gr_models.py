from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class GREvidence:
    evidence_id: str
    evidence_type: str
    record_status: str
    superseded_by: Optional[str]
    created_at: str
    created_by: str


@dataclass(frozen=True)
class GRMetadataRevision:
    revision_id: str
    evidence_id: str
    revision_no: int
    gr_number: str
    issuing_department: str
    issue_date: str
    validity_start: Optional[str]
    validity_end: Optional[str]
    source_url: Optional[str]
    change_reason: str
    recorded_at: str
    recorded_by: str


@dataclass(frozen=True)
class GRDocument:
    document_id: str
    evidence_id: str
    document_role: str
    original_filename: str
    storage_relative_path: str
    sha256: str
    mime_type: str
    file_size: int
    created_at: str
    created_by: str


@dataclass(frozen=True)
class ServiceGRLink:
    link_id: str
    evidence_id: str
    service_kind: str
    service_id: str
    relationship_type: str
    notes: Optional[str]
    created_at: str
    created_by: str
