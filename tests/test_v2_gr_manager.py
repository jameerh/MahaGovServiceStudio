import tempfile
import unittest
from pathlib import Path

from app.core.database import Database
from app.domain.gr_service import GRService
from app.repositories.gr_repository import GRRepository
from app.services.document_importer import DocumentImporter
from app.services.document_integrity_checker import DocumentIntegrityChecker
from app.services.document_storage import DocumentStorage


def _sample_doc():
    return {
        "schema_version": "2026.8",
        "portals": [
            {
                "portal_id": "portal-1",
                "portal_name_en": "Aaple Sarkar",
                "portal_name_mr": "आपले सरकार",
                "departments": [
                    {
                        "department_id": "dept-1",
                        "department_name_en": "Revenue",
                        "department_name_mr": "महसूल",
                        "sub_departments": [
                            {
                                "sub_department_id": "sub-1",
                                "sub_department_name_en": "Tehsil",
                                "sub_department_name_mr": "तहसील",
                                "services": [
                                    {
                                        "service_id": "svc-1",
                                        "service_name_en": "Income Certificate",
                                        "service_name_mr": "उत्पन्नाचा दाखला",
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ],
    }


class V2GRManagerWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "test.sqlite3"
        self.db = Database(self.db_path)
        self.db.import_document(_sample_doc(), "init.json")
        self.repo = GRRepository(self.db)
        self.gr_service = GRService(self.repo)
        self.storage = DocumentStorage(self.root / "gr_documents")
        self.importer = DocumentImporter(self.repo, self.storage)
        self.checker = DocumentIntegrityChecker(self.storage)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_end_to_end_gr_manager_workflow_and_restart_persistence(self):
        # 1. Create and register GR
        created = self.gr_service.create_gr_with_initial_metadata(
            "GR", "GR-2026-900", "Revenue", "2026-04-01"
        )
        eid = created["evidence"].evidence_id

        # 2. Import PDF and verify SHA-256
        pdf = self.root / "gr900.pdf"
        pdf.write_bytes(b"%PDF-1.4\nGR 900 content\n%%EOF\n")
        doc = self.importer.import_pdf(eid, pdf)
        self.assertEqual(self.checker.verify_document(doc)["status"], "OK")

        # 3. Create metadata revision and compare
        self.repo.add_metadata_revision(eid, "GR-2026-900-A", "Revenue", "2026-04-01", "Amended number")
        revs = self.repo.get_revision_history(eid)
        self.assertEqual(len(revs), 2)
        self.assertEqual(revs[0].gr_number, "GR-2026-900")
        self.assertEqual(revs[1].gr_number, "GR-2026-900-A")

        # 4. Link and unlink service
        self.repo.link_service(eid, "svc-1", "CREATED_BY")
        self.assertEqual(len(self.repo.get_evidence_for_service("svc-1")), 1)
        self.repo.unlink_service(eid, "svc-1", "CREATED_BY", "Re-linked later")
        self.assertEqual(len(self.repo.get_evidence_for_service("svc-1")), 0)

        # 5. Restart persistence
        self.db.close()
        self.db = Database(self.db_path)
        self.repo = GRRepository(self.db)
        reloaded = self.repo.get_evidence_with_latest_revision(eid)
        self.assertEqual(reloaded["latest_revision"].gr_number, "GR-2026-900-A")
        self.assertEqual(self.db.integrity_check(), "ok")
