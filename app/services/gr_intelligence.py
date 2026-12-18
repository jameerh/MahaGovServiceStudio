from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.core.database import Database


@dataclass(frozen=True)
class GRExtractionResult:
    gr_number: str | None
    issue_date: str | None
    issuing_department: str | None
    scheme_name: str | None
    eligibility_conditions: list[str] = field(default_factory=list)
    required_documents: list[str] = field(default_factory=list)
    supersedes_gr_numbers: list[str] = field(default_factory=list)
    is_amendment: bool = False
    source_document_id: str | None = None
    source_sha256: str | None = None
    page_references: list[int] = field(default_factory=list)
    verification_status: str = "UNVERIFIED_EXTRACTION"


class GRIntelligenceExtractor:
    """Extracts structured GR metadata and service-link suggestions with provenance."""

    _GR_NO_RE = re.compile(r"(?:GR\s*No\.?|शासन\s*निर्णय\s*क्र\.?)\s*[:\-]?\s*([A-Za-z0-9\-/]+)", re.IGNORECASE)
    _DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{2}[/-]\d{2}[/-]\d{4})\b")
    _DEPT_RE = re.compile(r"(?:Department|विभाग)\s*[:\-]\s*([^\n\r]+)", re.IGNORECASE)
    _SCHEME_RE = re.compile(r"(?:Scheme|योजना)\s*[:\-]\s*([^\n\r]+)", re.IGNORECASE)
    _SUPERSEDE_RE = re.compile(r"(?:supersedes|in\s+supersession\s+of|अधिक्रमित)\s+(?:GR\s*No\.?\s*)?([A-Za-z0-9\-/]+)", re.IGNORECASE)

    @classmethod
    def extract_from_pages(
        cls,
        pages: list[str],
        source_document_id: str | None = None,
        source_sha256: str | None = None,
    ) -> GRExtractionResult:
        full_text = "\n".join(pages)
        page_refs = [idx + 1 for idx, p in enumerate(pages) if p.strip()]

        gr_m = cls._GR_NO_RE.search(full_text)
        date_m = cls._DATE_RE.search(full_text)
        dept_m = cls._DEPT_RE.search(full_text)
        scheme_m = cls._SCHEME_RE.search(full_text)

        elig: list[str] = []
        docs: list[str] = []
        for line in full_text.splitlines():
            clean = line.strip(" -•\t")
            low = clean.casefold()
            if not clean:
                continue
            if any(k in low for k in ("eligible", "eligibility", "पात्रता", "income limit", "age limit")):
                elig.append(clean)
            if any(k in low for k in ("aadhaar", "aadhar", "ration card", "certificate", "आधार", "दाखला", "document")):
                docs.append(clean)

        supersedes = cls._SUPERSEDE_RE.findall(full_text)
        is_amendment = bool(supersedes or re.search(r"\b(amendment|corrigendum|शुद्धीपत्रक|सुधारणा)\b", full_text, re.IGNORECASE))

        return GRExtractionResult(
            gr_number=gr_m.group(1).strip() if gr_m else None,
            issue_date=date_m.group(1).strip() if date_m else None,
            issuing_department=dept_m.group(1).strip() if dept_m else None,
            scheme_name=scheme_m.group(1).strip() if scheme_m else None,
            eligibility_conditions=elig,
            required_documents=docs,
            supersedes_gr_numbers=supersedes,
            is_amendment=is_amendment,
            source_document_id=source_document_id,
            source_sha256=source_sha256,
            page_references=page_refs,
            verification_status="UNVERIFIED_EXTRACTION",
        )

    @staticmethod
    def suggest_service_links(db: Database, extraction: GRExtractionResult) -> list[dict[str, Any]]:
        query = extraction.scheme_name or extraction.issuing_department or ""
        if not query.strip():
            return []
        rows = db.list_records(kind="service", query=query)
        return [
            {
                "service_id": r["record_id"],
                "name_en": r["name_en"],
                "name_mr": r["name_mr"],
                "suggested_relationship": "MODIFIED_BY" if extraction.is_amendment else "IMPLEMENTS",
                "verification_status": extraction.verification_status,
            }
            for r in rows[:10]
        ]
