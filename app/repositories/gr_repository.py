from __future__ import annotations

import uuid
from typing import Any

from app.core.database import Database, utc_now
from app.domain.gr_models import GRDocument, GREvidence, GRMetadataRevision, ServiceGRLink
from app.domain.gr_validation import (
    validate_document_role,
    validate_evidence_type,
    validate_iso_date,
    validate_lifecycle_transition,
    validate_relationship_type,
    validate_sha256,
    validate_storage_relative_path,
    validate_validity_range,
)


def _row_to_evidence(row) -> GREvidence:
    return GREvidence(
        evidence_id=row["evidence_id"],
        evidence_type=row["evidence_type"],
        record_status=row["record_status"],
        superseded_by=row["superseded_by"],
        created_at=row["created_at"],
        created_by=row["created_by"],
    )


def _row_to_revision(row) -> GRMetadataRevision:
    return GRMetadataRevision(
        revision_id=row["revision_id"],
        evidence_id=row["evidence_id"],
        revision_no=int(row["revision_no"]),
        gr_number=row["gr_number"],
        issuing_department=row["issuing_department"],
        issue_date=row["issue_date"],
        validity_start=row["validity_start"],
        validity_end=row["validity_end"],
        source_url=row["source_url"],
        change_reason=row["change_reason"],
        recorded_at=row["recorded_at"],
        recorded_by=row["recorded_by"],
    )


def _row_to_document(row) -> GRDocument:
    return GRDocument(
        document_id=row["document_id"],
        evidence_id=row["evidence_id"],
        document_role=row["document_role"],
        original_filename=row["original_filename"],
        storage_relative_path=row["storage_relative_path"],
        sha256=row["sha256"],
        mime_type=row["mime_type"],
        file_size=int(row["file_size"]),
        created_at=row["created_at"],
        created_by=row["created_by"],
    )


def _row_to_link(row) -> ServiceGRLink:
    return ServiceGRLink(
        link_id=row["link_id"],
        evidence_id=row["evidence_id"],
        service_kind=row["service_kind"],
        service_id=row["service_id"],
        relationship_type=row["relationship_type"],
        notes=row["notes"],
        created_at=row["created_at"],
        created_by=row["created_by"],
    )


class GRRepository:
    """Repository for immutable GR evidence, metadata revisions, documents, and service links."""

    def __init__(self, db: Database):
        self.db = db

    def create_evidence(self, evidence_type: str, evidence_id: str | None = None) -> GREvidence:
        validate_evidence_type(evidence_type)
        eid = self.db.create_gr_evidence(evidence_type, evidence_id=evidence_id)
        row = self.db.conn.execute("SELECT * FROM gr_evidence WHERE evidence_id=?", (eid,)).fetchone()
        return _row_to_evidence(row)

    def add_metadata_revision(
        self,
        evidence_id: str,
        gr_number: str,
        issuing_department: str,
        issue_date: str,
        change_reason: str,
        validity_start: str | None = None,
        validity_end: str | None = None,
        source_url: str | None = None,
        revision_no: int | None = None,
    ) -> GRMetadataRevision:
        validate_iso_date(issue_date, "issue_date")
        validate_validity_range(validity_start, validity_end)
        if revision_no is None:
            row = self.db.conn.execute(
                "SELECT COALESCE(MAX(revision_no), 0) AS max_rev FROM gr_metadata_revisions WHERE evidence_id=?",
                (evidence_id,),
            ).fetchone()
            revision_no = int(row["max_rev"]) + 1
        elif revision_no <= 0:
            raise ValueError("revision_no must be > 0.")

        rid = self.db.add_gr_metadata_revision(
            evidence_id=evidence_id,
            revision_no=revision_no,
            gr_number=gr_number,
            issuing_department=issuing_department,
            issue_date=issue_date,
            change_reason=change_reason,
            validity_start=validity_start,
            validity_end=validity_end,
            source_url=source_url,
        )
        row = self.db.conn.execute("SELECT * FROM gr_metadata_revisions WHERE revision_id=?", (rid,)).fetchone()
        return _row_to_revision(row)

    def get_evidence_with_latest_revision(self, evidence_id: str) -> dict[str, Any] | None:
        ev_row = self.db.conn.execute("SELECT * FROM gr_evidence WHERE evidence_id=?", (evidence_id,)).fetchone()
        if not ev_row:
            return None
        rev_row = self.db.conn.execute(
            "SELECT * FROM gr_metadata_revisions WHERE evidence_id=? ORDER BY revision_no DESC LIMIT 1",
            (evidence_id,),
        ).fetchone()
        return {
            "evidence": _row_to_evidence(ev_row),
            "latest_revision": _row_to_revision(rev_row) if rev_row else None,
        }

    def get_revision_history(self, evidence_id: str) -> list[GRMetadataRevision]:
        rows = self.db.conn.execute(
            "SELECT * FROM gr_metadata_revisions WHERE evidence_id=? ORDER BY revision_no ASC",
            (evidence_id,),
        ).fetchall()
        return [_row_to_revision(r) for r in rows]

    def attach_document(
        self,
        evidence_id: str,
        document_role: str,
        original_filename: str,
        storage_relative_path: str,
        sha256: str,
        mime_type: str,
        file_size: int,
    ) -> GRDocument:
        validate_document_role(document_role)
        clean_sha = validate_sha256(sha256)
        validate_storage_relative_path(storage_relative_path)
        did = self.db.attach_gr_document(
            evidence_id=evidence_id,
            document_role=document_role,
            original_filename=original_filename,
            storage_relative_path=storage_relative_path,
            sha256=clean_sha,
            mime_type=mime_type,
            file_size=file_size,
        )
        row = self.db.conn.execute("SELECT * FROM gr_documents WHERE document_id=?", (did,)).fetchone()
        return _row_to_document(row)

    def get_documents(self, evidence_id: str) -> list[GRDocument]:
        rows = self.db.conn.execute(
            "SELECT * FROM gr_documents WHERE evidence_id=? ORDER BY created_at ASC, document_id ASC",
            (evidence_id,),
        ).fetchall()
        return [_row_to_document(r) for r in rows]

    def link_service(self, evidence_id: str, service_id: str, relationship_type: str, notes: str = "") -> ServiceGRLink:
        validate_relationship_type(relationship_type)
        lid = self.db.link_service_gr(evidence_id, service_id, relationship_type, notes=notes)
        row = self.db.conn.execute("SELECT * FROM service_gr_links WHERE link_id=?", (lid,)).fetchone()
        return _row_to_link(row)

    def unlink_service(self, evidence_id: str, service_id: str, relationship_type: str, reason: str = "") -> bool:
        validate_relationship_type(relationship_type)
        row = self.db.conn.execute(
            "SELECT * FROM service_gr_links WHERE evidence_id=? AND service_kind='service' AND service_id=? AND relationship_type=?",
            (evidence_id, service_id, relationship_type),
        ).fetchone()
        if not row:
            return False
        payload = {
            "link_id": row["link_id"],
            "evidence_id": evidence_id,
            "service_kind": "service",
            "service_id": service_id,
            "relationship_type": relationship_type,
            "reason": reason,
        }
        with self.db.conn:
            self.db.conn.execute("DELETE FROM service_gr_links WHERE link_id=?", (row["link_id"],))
            self.db._audit("GR_SERVICE_UNLINKED", "service_gr_links", row["link_id"], payload)
            self.db._enqueue_outbox("service_gr_links", row["link_id"], "DELETE", 0, payload)
        return True

    def supersede_evidence(self, evidence_id: str, superseded_by: str) -> GREvidence:
        row = self.db.conn.execute("SELECT * FROM gr_evidence WHERE evidence_id=?", (evidence_id,)).fetchone()
        if not row:
            raise KeyError(evidence_id)
        validate_lifecycle_transition(row["record_status"], "SUPERSEDED", superseded_by=superseded_by, evidence_id=evidence_id)
        self.db.supersede_gr_evidence(evidence_id, superseded_by)
        updated = self.db.conn.execute("SELECT * FROM gr_evidence WHERE evidence_id=?", (evidence_id,)).fetchone()
        return _row_to_evidence(updated)

    def withdraw_evidence(self, evidence_id: str, reason: str = "") -> GREvidence:
        row = self.db.conn.execute("SELECT * FROM gr_evidence WHERE evidence_id=?", (evidence_id,)).fetchone()
        if not row:
            raise KeyError(evidence_id)
        validate_lifecycle_transition(row["record_status"], "WITHDRAWN", evidence_id=evidence_id)
        with self.db.conn:
            self.db.conn.execute(
                "UPDATE gr_evidence SET record_status='WITHDRAWN' WHERE evidence_id=?",
                (evidence_id,),
            )
            self.db._audit("GR_EVIDENCE_WITHDRAWN", "gr_evidence", evidence_id, {"reason": reason})
            self.db._enqueue_outbox("gr_evidence", evidence_id, "UPSERT", 1, {"record_status": "WITHDRAWN", "reason": reason})
        updated = self.db.conn.execute("SELECT * FROM gr_evidence WHERE evidence_id=?", (evidence_id,)).fetchone()
        return _row_to_evidence(updated)

    def search_evidence(
        self,
        gr_number: str = "",
        issuing_department: str = "",
        issue_date: str = "",
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT e.*, r.revision_id, r.revision_no, r.gr_number, r.issuing_department,
                   r.issue_date, r.validity_start, r.validity_end, r.source_url,
                   r.change_reason, r.recorded_at, r.recorded_by
            FROM gr_evidence e
            JOIN gr_metadata_revisions r ON r.evidence_id = e.evidence_id
            WHERE r.revision_no = (
                SELECT MAX(r2.revision_no) FROM gr_metadata_revisions r2 WHERE r2.evidence_id = e.evidence_id
            )
        """
        args: list[str] = []
        if gr_number.strip():
            sql += " AND r.gr_number LIKE ?"
            args.append(f"%{gr_number.strip()}%")
        if issuing_department.strip():
            sql += " AND r.issuing_department LIKE ?"
            args.append(f"%{issuing_department.strip()}%")
        if issue_date.strip():
            sql += " AND r.issue_date = ?"
            args.append(issue_date.strip())
        sql += " ORDER BY r.issue_date DESC, r.gr_number ASC, e.evidence_id ASC"
        rows = self.db.conn.execute(sql, args).fetchall()
        return [{"evidence": _row_to_evidence(row), "latest_revision": _row_to_revision(row)} for row in rows]

    def get_evidence_for_service(self, service_id: str) -> list[dict[str, Any]]:
        rows = self.db.conn.execute(
            """SELECT l.*, e.evidence_type, e.record_status, e.superseded_by, e.created_at AS ev_created_at, e.created_by AS ev_created_by
               FROM service_gr_links l
               JOIN gr_evidence e ON e.evidence_id = l.evidence_id
               WHERE l.service_kind='service' AND l.service_id=?
               ORDER BY l.created_at ASC, l.link_id ASC""",
            (service_id,),
        ).fetchall()
        results = []
        for row in rows:
            ev_bundle = self.get_evidence_with_latest_revision(row["evidence_id"])
            results.append({
                "link": _row_to_link(row),
                "evidence": ev_bundle["evidence"] if ev_bundle else None,
                "latest_revision": ev_bundle["latest_revision"] if ev_bundle else None,
            })
        return results
