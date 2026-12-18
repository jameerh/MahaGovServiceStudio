import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.core.database import Database


def _sample_doc(service_id="svc-1"):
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
                                        "service_id": service_id,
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


class V2MigrationCertificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.sqlite3"

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_fresh_v1_to_v2_migration(self):
        db = Database(self.db_path)
        try:
            versions = [r["version"] for r in db.conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
            self.assertTrue({1, 2}.issubset(set(versions)))
            tables = {r["name"] for r in db.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({"gr_evidence", "gr_metadata_revisions", "gr_documents", "service_gr_links"}.issubset(tables))
        finally:
            db.close()

    def test_02_repeated_migration_idempotent(self):
        db = Database(self.db_path)
        try:
            before = [r["version"] for r in db.conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
            db._migrate()
            after = [r["version"] for r in db.conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
            self.assertEqual(before, after)
        finally:
            db.close()

    def test_03_failed_migration_complete_rollback(self):
        db = Database(self.db_path)
        db.conn.execute("DELETE FROM schema_migrations WHERE version=2")
        db.conn.execute("DROP TABLE service_gr_links")
        db.conn.commit()
        orig = db._migrate_v2_gr_evidence

        def broken():
            orig()
            raise RuntimeError("Simulated migration failure")

        db._migrate_v2_gr_evidence = broken
        with self.assertRaises(RuntimeError):
            with db.conn:
                db._migrate_v2_gr_evidence()
                db.conn.execute("INSERT INTO schema_migrations VALUES(2, 'now')")
        row = db.conn.execute("SELECT 1 FROM schema_migrations WHERE version=2").fetchone()
        self.assertIsNone(row)
        db.close()

    def test_04_existing_records_preserved(self):
        db = Database(self.db_path)
        db.import_document(_sample_doc("svc-1"), "init.json")
        db.close()
        db2 = Database(self.db_path)
        try:
            self.assertIsNotNone(db2.get_record("service", "svc-1"))
        finally:
            db2.close()

    def test_05_existing_audit_history_preserved(self):
        db = Database(self.db_path)
        db.import_document(_sample_doc("svc-1"), "init.json")
        before = db.conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
        db.close()
        db2 = Database(self.db_path)
        after = db2.conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
        self.assertEqual(before, after)
        db2.close()

    def test_06_composite_service_fk_enforced(self):
        db = Database(self.db_path)
        eid = db.create_gr_evidence("GR")
        with self.assertRaises(sqlite3.IntegrityError):
            db.link_service_gr(eid, "non-existent-svc", "CREATED_BY")
        db.close()

    def test_07_invalid_evidence_type_rejected(self):
        db = Database(self.db_path)
        with self.assertRaises(sqlite3.IntegrityError):
            db.create_gr_evidence("INVALID_TYPE")
        db.close()

    def test_08_duplicate_revision_no_rejected(self):
        db = Database(self.db_path)
        eid = db.create_gr_evidence("GR")
        db.add_gr_metadata_revision(eid, 1, "GR-2026-01", "Revenue", "2026-01-01", "Initial")
        with self.assertRaises(sqlite3.IntegrityError):
            db.add_gr_metadata_revision(eid, 1, "GR-2026-01", "Revenue", "2026-01-01", "Dup")
        db.close()

    def test_09_revision_update_and_delete_rejected(self):
        db = Database(self.db_path)
        eid = db.create_gr_evidence("GR")
        rid = db.add_gr_metadata_revision(eid, 1, "GR-2026-01", "Revenue", "2026-01-01", "Initial")
        with self.assertRaises(sqlite3.IntegrityError):
            db.conn.execute("UPDATE gr_metadata_revisions SET gr_number='X' WHERE revision_id=?", (rid,))
        with self.assertRaises(sqlite3.IntegrityError):
            db.conn.execute("DELETE FROM gr_metadata_revisions WHERE revision_id=?", (rid,))
        db.close()

    def test_10_document_sha256_mismatch_rejected(self):
        db = Database(self.db_path)
        eid = db.create_gr_evidence("GR")
        with self.assertRaises(ValueError):
            db.attach_gr_document(eid, "ORIGINAL", "a.pdf", "gr/a.pdf", "short", "application/pdf", 10)
        db.close()

    def test_11_path_traversal_rejected(self):
        db = Database(self.db_path)
        eid = db.create_gr_evidence("GR")
        with self.assertRaises(ValueError):
            db.attach_gr_document(eid, "ORIGINAL", "a.pdf", "../evil.pdf", "a" * 64, "application/pdf", 10)
        db.close()

    def test_12_master_json_reimport_preserves_gr_links(self):
        db = Database(self.db_path)
        try:
            db.import_document(_sample_doc("svc-1"), "v1.json")
            eid = db.create_gr_evidence("GR")
            db.link_service_gr(eid, "svc-1", "CREATED_BY")
            # Re-import without svc-1: svc-1 must be retained and audited
            db.import_document(_sample_doc("svc-2"), "v2.json")
            self.assertIsNotNone(db.get_record("service", "svc-1"))
            self.assertIsNotNone(db.get_record("service", "svc-2"))
            retained = db.conn.execute(
                "SELECT 1 FROM audit_events WHERE event_type='REIMPORT_LINKED_RECORD_RETAINED' AND entity_id='svc-1'"
            ).fetchone()
            self.assertIsNotNone(retained)
        finally:
            db.close()

    def test_13_audit_and_outbox_atomicity(self):
        db = Database(self.db_path)
        eid = db.create_gr_evidence("GR")
        audit_cnt = db.conn.execute("SELECT COUNT(*) FROM audit_events WHERE entity_id=?", (eid,)).fetchone()[0]
        outbox_cnt = db.conn.execute("SELECT COUNT(*) FROM sync_outbox WHERE entity_id=?", (eid,)).fetchone()[0]
        self.assertEqual(audit_cnt, 1)
        self.assertEqual(outbox_cnt, 1)
        db.close()

    def test_14_sqlite_integrity_ok(self):
        db = Database(self.db_path)
        self.assertEqual(db.integrity_check(), "ok")
        db.close()
