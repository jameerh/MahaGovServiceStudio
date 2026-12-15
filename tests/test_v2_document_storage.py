import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.core.database import Database
from app.repositories.gr_repository import GRRepository
from app.services.document_importer import DocumentImporter
from app.services.document_integrity_checker import DocumentIntegrityChecker
from app.services.document_storage import DocumentStorage
from app.services.sha256_service import SHA256Service


def _write_valid_pdf(path: Path, body: bytes = b"Hello GR PDF") -> Path:
    content = b"%PDF-1.4\n" + body + b"\n%%EOF\n"
    path.write_bytes(content)
    return path


class V2DocumentStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = Database(self.root / "test.sqlite3")
        self.repo = GRRepository(self.db)
        self.storage = DocumentStorage(self.root / "gr_documents")
        self.importer = DocumentImporter(self.repo, self.storage)
        self.checker = DocumentIntegrityChecker(self.storage)
        self.ev = self.repo.create_evidence("GR")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_valid_pdf_import_and_sha256_correctness(self):
        src = _write_valid_pdf(self.root / "sample_gr.pdf")
        expected_sha = SHA256Service.compute_file(src)
        doc = self.importer.import_pdf(self.ev.evidence_id, src)
        self.assertEqual(doc.sha256, expected_sha)
        self.assertEqual(doc.mime_type, "application/pdf")
        self.assertNotEqual(doc.storage_relative_path, "sample_gr.pdf")
        self.assertEqual(self.checker.verify_document(doc)["status"], "OK")

    def test_invalid_pdf_rejected(self):
        bad_ext = self.root / "not_pdf.txt"
        bad_ext.write_bytes(b"%PDF-1.4\n%%EOF\n")
        with self.assertRaises(ValueError):
            self.importer.import_pdf(self.ev.evidence_id, bad_ext)

        bad_sig = self.root / "fake.pdf"
        bad_sig.write_bytes(b"NOTAPDF\n%%EOF\n")
        with self.assertRaises(ValueError):
            self.importer.import_pdf(self.ev.evidence_id, bad_sig)

        no_eof = self.root / "truncated.pdf"
        no_eof.write_bytes(b"%PDF-1.4\nbody")
        with self.assertRaises(ValueError):
            self.importer.import_pdf(self.ev.evidence_id, no_eof)

    def test_post_import_tampering_detected(self):
        src = _write_valid_pdf(self.root / "tamper.pdf")
        doc = self.importer.import_pdf(self.ev.evidence_id, src)
        stored = self.storage.resolve_safe_path(doc.storage_relative_path)
        stored.write_bytes(b"%PDF-1.4\nTAMPERED\n%%EOF\n")
        res = self.checker.verify_document(doc)
        self.assertEqual(res["status"], "TAMPERED")

    def test_duplicate_document_creates_separate_immutable_record(self):
        src = _write_valid_pdf(self.root / "dup.pdf")
        d1 = self.importer.import_pdf(self.ev.evidence_id, src, document_role="ORIGINAL")
        d2 = self.importer.import_pdf(self.ev.evidence_id, src, document_role="ANNEXURE")
        self.assertNotEqual(d1.document_id, d2.document_id)
        self.assertNotEqual(d1.storage_relative_path, d2.storage_relative_path)

    def test_path_traversal_rejected(self):
        with self.assertRaises(ValueError):
            self.storage.resolve_safe_path("../outside.pdf")
        with self.assertRaises(ValueError):
            self.storage.resolve_safe_path("C:/Windows/win.ini")

    def test_oversized_file_rejected(self):
        src = _write_valid_pdf(self.root / "big.pdf", body=b"x" * 2048)
        with self.assertRaises(ValueError):
            self.importer.import_pdf(self.ev.evidence_id, src, max_bytes=512)

    def test_interrupted_import_cleans_up_tmp(self):
        src = _write_valid_pdf(self.root / "mismatch.pdf")
        with self.assertRaises(ValueError):
            self.storage.store_atomic(src, expected_sha256="0" * 64)
        self.assertEqual(list(self.storage.base_dir.glob("*.tmp")), [])
        self.assertEqual(list(self.storage.base_dir.glob("*.pdf")), [])

    def test_database_failure_cleans_up_imported_file(self):
        src = _write_valid_pdf(self.root / "dbfail.pdf")
        with self.assertRaises(sqlite3.IntegrityError):
            # Non-existent evidence_id triggers FK failure in DB
            self.importer.import_pdf("non-existent-evidence", src)
        self.assertEqual(list(self.storage.base_dir.glob("*.pdf")), [])

    def test_existing_document_immutability(self):
        src = _write_valid_pdf(self.root / "immut.pdf")
        doc = self.importer.import_pdf(self.ev.evidence_id, src)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.conn.execute("UPDATE gr_documents SET original_filename='x.pdf' WHERE document_id=?", (doc.document_id,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.conn.execute("DELETE FROM gr_documents WHERE document_id=?", (doc.document_id,))

    def test_missing_document_detected(self):
        src = _write_valid_pdf(self.root / "missing.pdf")
        doc = self.importer.import_pdf(self.ev.evidence_id, src)
        self.storage.resolve_safe_path(doc.storage_relative_path).unlink()
        res = self.checker.verify_document(doc)
        self.assertEqual(res["status"], "MISSING")
