import tempfile
import unittest
from pathlib import Path

from app.core.database import Database
from app.services.gr_intelligence import GRIntelligenceExtractor


def _sample_doc():
    return {
        "schema_version": "2026.8",
        "portals": [
            {
                "portal_id": "p1",
                "portal_name_en": "Aaple Sarkar",
                "portal_name_mr": "आपले सरकार",
                "departments": [
                    {
                        "department_id": "d1",
                        "department_name_en": "Agriculture",
                        "department_name_mr": "कृषी",
                        "sub_departments": [
                            {
                                "sub_department_id": "s1",
                                "sub_department_name_en": "Farmer",
                                "sub_department_name_mr": "शेतकरी",
                                "services": [
                                    {
                                        "service_id": "svc-farmer-id",
                                        "service_name_en": "Farmer ID",
                                        "service_name_mr": "शेतकरी ओळखपत्र",
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ],
    }


class GRIntelligenceTests(unittest.TestCase):
    def test_extract_metadata_eligibility_docs_amendment_and_provenance(self):
        pages = [
            "Department: Agriculture\nGR No: AGR-2026-42\nDate: 2026-05-12\nScheme: Farmer ID\n",
            "Eligibility: Small and marginal farmers are eligible.\nRequired: Aadhaar card and 7/12 extract certificate.\nThis GR supersedes GR No AGR-2024-10.\n",
        ]
        res = GRIntelligenceExtractor.extract_from_pages(
            pages, source_document_id="doc-1", source_sha256="a" * 64
        )
        self.assertEqual(res.gr_number, "AGR-2026-42")
        self.assertEqual(res.issue_date, "2026-05-12")
        self.assertEqual(res.issuing_department, "Agriculture")
        self.assertEqual(res.scheme_name, "Farmer ID")
        self.assertTrue(len(res.eligibility_conditions) >= 1)
        self.assertTrue(len(res.required_documents) >= 1)
        self.assertEqual(res.supersedes_gr_numbers, ["AGR-2024-10"])
        self.assertTrue(res.is_amendment)
        self.assertEqual(res.source_document_id, "doc-1")
        self.assertEqual(res.page_references, [1, 2])
        self.assertEqual(res.verification_status, "UNVERIFIED_EXTRACTION")

        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "test.sqlite3")
            db.import_document(_sample_doc(), "init.json")
            suggestions = GRIntelligenceExtractor.suggest_service_links(db, res)
            self.assertEqual(len(suggestions), 1)
            self.assertEqual(suggestions[0]["service_id"], "svc-farmer-id")
            self.assertEqual(suggestions[0]["suggested_relationship"], "MODIFIED_BY")
            self.assertEqual(suggestions[0]["verification_status"], "UNVERIFIED_EXTRACTION")
            db.close()
