from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.repositories.gr_repository import GRRepository


class GRService:
    """Domain service coordinating GR evidence operations."""

    def __init__(self, repo: GRRepository):
        self.repo = repo

    def create_gr_with_initial_metadata(
        self,
        evidence_type: str,
        gr_number: str,
        issuing_department: str,
        issue_date: str,
        change_reason: str = "Initial registration",
        validity_start: str | None = None,
        validity_end: str | None = None,
        source_url: str | None = None,
    ):
        ev = self.repo.create_evidence(evidence_type)
        rev = self.repo.add_metadata_revision(
            evidence_id=ev.evidence_id,
            gr_number=gr_number,
            issuing_department=issuing_department,
            issue_date=issue_date,
            change_reason=change_reason,
            validity_start=validity_start,
            validity_end=validity_end,
            source_url=source_url,
            revision_no=1,
        )
        return {"evidence": ev, "latest_revision": rev}
