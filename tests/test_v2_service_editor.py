import json
import tempfile
import unittest
from pathlib import Path

from app.core.database import Database
from app.domain.gr_service import GRService
from app.domain.service_editor import (
    extract_structured_fields,
    merge_structured_fields,
    validate_structured_fields,
)
from app.repositories.gr_repository import GRRepository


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
                                        "custom_legacy_tag": "preserve-me",
                                        "sla_days": 15,
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ],
    }


class V2ServiceEditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.sqlite3"
        self.db = Database(self.db_path)
        self.db.import_document(_sample_doc(), "init.json")
        self.gr_repo = GRRepository(self.db)
        self.gr_service = GRService(self.gr_repo)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_english_marathi_editing_and_unknown_field_preservation(self):
        row = self.db.get_record("service", "svc-1")
        orig = json.loads(row["payload_json"])
        fields = extract_structured_fields(orig)
        fields["service_name_en"] = "Income Certificate (Updated)"
        fields["service_name_mr"] = "उत्पन्नाचा दाखला (अद्ययावत)"
        fields["beneficiary_type"] = "Citizens"
        fields["official_url"] = "https://aaplesarkar.mahaonline.gov.in/"
        merged = merge_structured_fields(orig, fields)

        self.assertEqual(merged["custom_legacy_tag"], "preserve-me")
        self.assertEqual(merged["sla_days"], 15)

        self.db.update_service("svc-1", merged)
        self.db.close()

        # Reopen to verify persistence
        self.db = Database(self.db_path)
        reloaded = json.loads(self.db.get_record("service", "svc-1")["payload_json"])
        self.assertEqual(reloaded["service_name_en"], "Income Certificate (Updated)")
        self.assertEqual(reloaded["service_name_mr"], "उत्पन्नाचा दाखला (अद्ययावत)")
        self.assertEqual(reloaded["custom_legacy_tag"], "preserve-me")

    def test_validation_rejects_invalid_inputs(self):
        errors = validate_structured_fields({"service_id": "", "service_name_en": "", "official_url": "ftp://bad"})
        self.assertEqual(len(errors), 3)
        with self.assertRaises(ValueError):
            merge_structured_fields({"service_id": "svc-1"}, {"service_id": "svc-1", "service_name_en": ""})

    def test_gr_evidence_linking_and_audit_history(self):
        created = self.gr_service.create_gr_with_initial_metadata("GR", "GR-2026-55", "Revenue", "2026-03-01")
        self.gr_repo.link_service(created["evidence"].evidence_id, "svc-1", "IMPLEMENTS")
        linked = self.gr_repo.get_evidence_for_service("svc-1")
        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0]["latest_revision"].gr_number, "GR-2026-55")
