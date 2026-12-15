import json, unittest
from pathlib import Path
from app.core.validation import audit_document, flatten_records

class BundledDatasetTests(unittest.TestCase):
    def test_bundled_master_has_expected_shape_and_is_auditable(self):
        path=Path(__file__).resolve().parents[1]/"data"/"maharashtra_gov_services_master_tree_2026_v8.json"
        doc=json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(doc.get("schema_version"),"6.0.0")
        self.assertEqual(len(doc.get("portals",[])),11)
        audit=audit_document(doc)
        self.assertTrue(audit["valid"],audit["issues"][:5])
        counts=audit["counts"]
        self.assertEqual(counts["portal"],11)
        self.assertEqual(counts["service"],265)
        self.assertEqual(len(flatten_records(doc)),376)

if __name__=="__main__": unittest.main()
