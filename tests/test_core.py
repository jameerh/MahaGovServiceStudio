import json, tempfile, unittest
from pathlib import Path
from app.core.database import Database
from app.core.validation import audit_document, flatten_records

class CoreTests(unittest.TestCase):
    def sample(self):
        return {"schema_version":"1","portals":[{"portal_id":"p","portal_name_en":"Portal","departments":[{"department_id":"d","department_name_en":"Dept","sub_departments":[{"sub_department_id":"sd","sub_department_name_en":"Sub","services":[{"service_id":"s","service_name_en":"Service","service_name_mr":"सेवा","doc_list":[]}]}]}]}]}
    def test_flatten(self):
        self.assertEqual(len(flatten_records(self.sample())),4)
    def test_audit(self):
        self.assertTrue(audit_document(self.sample())["valid"])
    def test_import_export_edit_and_sync_outbox(self):
        with tempfile.TemporaryDirectory() as td:
            db=Database(Path(td)/"test.sqlite3")
            db.import_document(self.sample(),"sample.json")
            self.assertEqual(db.stats()["counts"]["service"],1)
            row=db.get_record("service","s")
            payload=json.loads(row["payload_json"]); payload["service_name_en"]="Updated"
            db.update_service("s",payload)
            self.assertEqual(json.loads(db.get_record("service","s")["payload_json"])["service_name_en"],"Updated")
            self.assertEqual(db.get_record("service","s")["revision"],2)
            self.assertEqual(db.conn.execute("SELECT COUNT(*) FROM sync_outbox").fetchone()[0],1)
            out=Path(td)/"out.json"; db.export_document(out)
            self.assertEqual(json.loads(out.read_text())["portals"][0]["departments"][0]["sub_departments"][0]["services"][0]["service_name_en"],"Updated")
            self.assertEqual(db.integrity_check(),"ok"); db.close()
    def test_duplicate_ids_detected(self):
        doc=self.sample(); doc["portals"].append(doc["portals"][0])
        self.assertFalse(audit_document(doc)["valid"])

if __name__=="__main__": unittest.main()
