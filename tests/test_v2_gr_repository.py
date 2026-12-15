import tempfile
import unittest
from pathlib import Path

from app.core.database import Database
from app.domain.gr_service import GRService
from app.repositories.gr_repository import GRRepository


def _sample_doc():
    return {
        "schema_version": "2026.8",
        "portals": [
            {
                "portal_id": "portal-1",
                "name_en": "Aaple Sarkar",
                "name_mr": "आपले सरकार",
                "departments": [
                    {
                        "department_id": "dept-1",
                        "name_en": "Revenue",
                        "name_mr": "महसूल",
                        "sub_departments": [
                            {
                                "sub_department_id": "sub-1",
                                "name_en": "Tehsil",
                                "name_mr": "तहसील",
                                "services": [
                                    {
                                        "service_id": "svc-1",
                                        "name_en": "Income Certificate",
                                        "name_mr": "उत्पन्नाचा दाखला",
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ],
    }


class V2GRRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.sqlite3")
        self.db.import_document(_sample_doc(), "init.json")
        self.repo = GRRepository(self.db)
        self.service = GRService(self.repo)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_create_and_retrieve_latest_revision_and_history(self):
        created = self.service.create_gr_with_initial_metadata(
            evidence_type="GR",
            gr_number="GR-2026-101",
            issuing_department="Revenue Department",
            issue_date="2026-02-10",
        )
        eid = created["evidence"].evidence_id
        rev2 = self.repo.add_metadata_revision(
            evidence_id=eid,
            gr_number="GR-2026-101-REV",
            issuing_department="Revenue Department",
            issue_date="2026-02-10",
            change_reason="Corrected GR number",
        )
        self.assertEqual(rev2.revision_no, 2)

        latest = self.repo.get_evidence_with_latest_revision(eid)
        self.assertEqual(latest["latest_revision"].gr_number, "GR-2026-101-REV")

        history = self.repo.get_revision_history(eid)
        self.assertEqual([r.revision_no for r in history], [1, 2])

    def test_validation_rejects_bad_dates_and_ranges(self):
        ev = self.repo.create_evidence("GR")
        with self.assertRaises(ValueError):
            self.repo.add_metadata_revision(ev.evidence_id, "GR-1", "Dept", "not-a-date", "Init")
        with self.assertRaises(ValueError):
            self.repo.add_metadata_revision(
                ev.evidence_id, "GR-1", "Dept", "2026-01-01", "Init",
                validity_start="2026-05-01", validity_end="2026-04-01",
            )

    def test_attach_and_retrieve_documents(self):
        ev = self.repo.create_evidence("CIRCULAR")
        doc = self.repo.attach_document(
            evidence_id=ev.evidence_id,
            document_role="ORIGINAL",
            original_filename="circular.pdf",
            storage_relative_path="2026/circular.pdf",
            sha256="a" * 64,
            mime_type="application/pdf",
            file_size=1024,
        )
        self.assertEqual(doc.original_filename, "circular.pdf")
        docs = self.repo.get_documents(ev.evidence_id)
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0].sha256, "a" * 64)

    def test_link_and_audited_unlink_service(self):
        ev = self.repo.create_evidence("GR")
        link = self.repo.link_service(ev.evidence_id, "svc-1", "CREATED_BY", notes="Primary GR")
        self.assertEqual(link.service_id, "svc-1")

        linked = self.repo.get_evidence_for_service("svc-1")
        self.assertEqual(len(linked), 1)

        removed = self.repo.unlink_service(ev.evidence_id, "svc-1", "CREATED_BY", reason="Entered in error")
        self.assertTrue(removed)
        self.assertEqual(self.repo.get_evidence_for_service("svc-1"), [])

        unlink_audit = self.db.conn.execute(
            "SELECT 1 FROM audit_events WHERE event_type='GR_SERVICE_UNLINKED' AND entity_id=?",
            (link.link_id,),
        ).fetchone()
        self.assertIsNotNone(unlink_audit)

    def test_lifecycle_transitions_supersede_and_withdraw(self):
        ev1 = self.repo.create_evidence("GR")
        ev2 = self.repo.create_evidence("CORRIGENDUM")
        sup = self.repo.supersede_evidence(ev1.evidence_id, ev2.evidence_id)
        self.assertEqual(sup.record_status, "SUPERSEDED")
        self.assertEqual(sup.superseded_by, ev2.evidence_id)

        with self.assertRaises(ValueError):
            self.repo.withdraw_evidence(ev1.evidence_id, "Cannot withdraw superseded")

        ev3 = self.repo.create_evidence("NOTIFICATION")
        wd = self.repo.withdraw_evidence(ev3.evidence_id, "Obsolete")
        self.assertEqual(wd.record_status, "WITHDRAWN")

    def test_search_evidence_deterministic(self):
        self.service.create_gr_with_initial_metadata("GR", "REV-2026-01", "Revenue", "2026-01-15")
        self.service.create_gr_with_initial_metadata("GR", "HOME-2026-02", "Home", "2026-02-20")

        res = self.repo.search_evidence(gr_number="REV-2026", issuing_department="Revenue", issue_date="2026-01-15")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["latest_revision"].gr_number, "REV-2026-01")
        self.assertEqual(self.db.integrity_check(), "ok")
