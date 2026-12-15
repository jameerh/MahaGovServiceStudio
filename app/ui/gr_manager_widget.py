from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.database import Database
from app.domain.gr_service import GRService
from app.repositories.gr_repository import GRRepository
from app.services.document_importer import DocumentImporter
from app.services.document_integrity_checker import DocumentIntegrityChecker
from app.services.document_storage import DocumentStorage


class GRManagerWidget(QWidget):
    """GR Evidence Manager UI reusing GRRepository, DocumentImporter, and DocumentIntegrityChecker."""

    def __init__(self, db: Database, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self.repo = GRRepository(db)
        self.gr_service = GRService(self.repo)
        self.storage = DocumentStorage()
        self.importer = DocumentImporter(self.repo, self.storage)
        self.checker = DocumentIntegrityChecker(self.storage)
        self.current_evidence_id: str | None = None
        self._build_ui()
        self.refresh_list()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # KPI bar
        kpi_row = QHBoxLayout()
        self.kpi_total = QLabel("Total GRs: 0")
        self.kpi_active = QLabel("Active: 0")
        self.kpi_superseded = QLabel("Superseded: 0")
        self.kpi_withdrawn = QLabel("Withdrawn: 0")
        for lbl in (self.kpi_total, self.kpi_active, self.kpi_superseded, self.kpi_withdrawn):
            lbl.setStyleSheet("background:white;border:1px solid #e1e7f0;border-radius:8px;padding:8px 14px;font-weight:700;color:#173b66;")
            kpi_row.addWidget(lbl)
        kpi_row.addStretch()
        add_btn = QPushButton("+ Add Government Resolution")
        add_btn.clicked.connect(self._open_add_gr_dialog)
        kpi_row.addWidget(add_btn)
        root.addLayout(kpi_row)

        # Search / filter bar
        search_row = QHBoxLayout()
        self.q_number = QLineEdit()
        self.q_number.setPlaceholderText("GR Number…")
        self.q_dept = QLineEdit()
        self.q_dept.setPlaceholderText("Issuing Department…")
        self.q_date = QLineEdit()
        self.q_date.setPlaceholderText("Issue Date (YYYY-MM-DD)…")
        self.q_status = QComboBox()
        self.q_status.addItems(["ALL", "ACTIVE", "SUPERSEDED", "WITHDRAWN"])
        search_btn = QPushButton("Search")
        search_btn.clicked.connect(self.refresh_list)
        reset_btn = QPushButton("Reset")
        reset_btn.setProperty("secondary", True)
        reset_btn.clicked.connect(self._reset_filters)
        for w in (self.q_number, self.q_dept, self.q_date, self.q_status, search_btn, reset_btn):
            search_row.addWidget(w)
        root.addLayout(search_row)

        # Splitter: Left GR Register, Right Detail Tabs
        split = QSplitter(Qt.Orientation.Horizontal)
        self.gr_table = QTableWidget(0, 5)
        self.gr_table.setHorizontalHeaderLabels(["GR Number", "Type", "Department", "Issue Date", "Status"])
        self.gr_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.gr_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.gr_table.itemSelectionChanged.connect(self._on_select_gr)
        split.addWidget(self.gr_table)

        detail = QWidget()
        dl = QVBoxLayout(detail)
        dl.setContentsMargins(0, 0, 0, 0)
        self.detail_header = QLabel("Select a GR evidence record")
        self.detail_header.setStyleSheet("font-size:13pt;font-weight:700;color:#173b66;")
        dl.addWidget(self.detail_header)

        action_bar = QHBoxLayout()
        self.btn_rev = QPushButton("New Metadata Revision")
        self.btn_rev.clicked.connect(self._open_add_revision_dialog)
        self.btn_import_pdf = QPushButton("Import PDF")
        self.btn_import_pdf.clicked.connect(self._import_pdf)
        self.btn_link_svc = QPushButton("Link Service")
        self.btn_link_svc.clicked.connect(self._open_link_service_dialog)
        self.btn_withdraw = QPushButton("Withdraw")
        self.btn_withdraw.setProperty("secondary", True)
        self.btn_withdraw.clicked.connect(self._withdraw_current)
        for b in (self.btn_rev, self.btn_import_pdf, self.btn_link_svc, self.btn_withdraw):
            b.setEnabled(False)
            action_bar.addWidget(b)
        action_bar.addStretch()
        dl.addLayout(action_bar)

        self.detail_tabs = QTabWidget()
        dl.addWidget(self.detail_tabs, 1)

        # Tab 1: Revision History
        self.rev_table = QTableWidget(0, 6)
        self.rev_table.setHorizontalHeaderLabels(["Rev #", "GR Number", "Department", "Issue Date", "Reason", "Recorded At"])
        self.rev_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.detail_tabs.addTab(self.rev_table, "Revision History")

        # Tab 2: Document Integrity
        doc_tab = QWidget()
        doc_lay = QVBoxLayout(doc_tab)
        self.doc_table = QTableWidget(0, 5)
        self.doc_table.setHorizontalHeaderLabels(["Filename", "Role", "Size", "SHA-256", "Integrity"])
        self.doc_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        doc_lay.addWidget(self.doc_table)
        open_pdf_btn = QPushButton("Open Selected PDF")
        open_pdf_btn.clicked.connect(self._open_selected_pdf)
        doc_lay.addWidget(open_pdf_btn)
        self.detail_tabs.addTab(doc_tab, "Document Integrity")

        # Tab 3: Linked Services
        svc_tab = QWidget()
        svc_lay = QVBoxLayout(svc_tab)
        self.svc_table = QTableWidget(0, 4)
        self.svc_table.setHorizontalHeaderLabels(["Service ID", "Relationship", "Notes", "Linked At"])
        self.svc_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        svc_lay.addWidget(self.svc_table)
        unlink_btn = QPushButton("Unlink Selected Service")
        unlink_btn.setProperty("secondary", True)
        unlink_btn.clicked.connect(self._unlink_selected_service)
        svc_lay.addWidget(unlink_btn)
        self.detail_tabs.addTab(svc_tab, "Linked Services")

        split.addWidget(detail)
        split.setSizes([520, 780])
        root.addWidget(split, 1)

    def _reset_filters(self):
        self.q_number.clear()
        self.q_dept.clear()
        self.q_date.clear()
        self.q_status.setCurrentIndex(0)
        self.refresh_list()

    def refresh_list(self):
        all_rows = self.repo.search_evidence()
        counts = {"ACTIVE": 0, "SUPERSEDED": 0, "WITHDRAWN": 0}
        for item in all_rows:
            st = item["evidence"].record_status
            if st in counts:
                counts[st] += 1
        self.kpi_total.setText(f"Total GRs: {len(all_rows)}")
        self.kpi_active.setText(f"Active: {counts['ACTIVE']}")
        self.kpi_superseded.setText(f"Superseded: {counts['SUPERSEDED']}")
        self.kpi_withdrawn.setText(f"Withdrawn: {counts['WITHDRAWN']}")

        filtered = self.repo.search_evidence(
            gr_number=self.q_number.text(),
            issuing_department=self.q_dept.text(),
            issue_date=self.q_date.text(),
        )
        status_filter = self.q_status.currentText()
        if status_filter != "ALL":
            filtered = [x for x in filtered if x["evidence"].record_status == status_filter]

        self.gr_table.setRowCount(0)
        for item in filtered:
            ev = item["evidence"]
            rev = item["latest_revision"]
            row = self.gr_table.rowCount()
            self.gr_table.insertRow(row)
            vals = [rev.gr_number, ev.evidence_type, rev.issuing_department, rev.issue_date, ev.record_status]
            for col, v in enumerate(vals):
                cell = QTableWidgetItem(v)
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, ev.evidence_id)
                self.gr_table.setItem(row, col, cell)

    def _on_select_gr(self):
        items = self.gr_table.selectedItems()
        if not items:
            return
        eid = self.gr_table.item(items[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        self.current_evidence_id = eid
        self._load_detail(eid)

    def _load_detail(self, eid: str):
        bundle = self.repo.get_evidence_with_latest_revision(eid)
        if not bundle:
            return
        ev = bundle["evidence"]
        rev = bundle["latest_revision"]
        self.detail_header.setText(f"{rev.gr_number} ({ev.evidence_type}) · {ev.record_status}")
        is_active = ev.record_status == "ACTIVE"
        for b in (self.btn_rev, self.btn_import_pdf, self.btn_link_svc):
            b.setEnabled(True)
        self.btn_withdraw.setEnabled(is_active)

        # Revisions
        revs = self.repo.get_revision_history(eid)
        self.rev_table.setRowCount(0)
        for r in revs:
            row = self.rev_table.rowCount()
            self.rev_table.insertRow(row)
            for col, v in enumerate([str(r.revision_no), r.gr_number, r.issuing_department, r.issue_date, r.change_reason, r.recorded_at]):
                self.rev_table.setItem(row, col, QTableWidgetItem(v))

        # Documents
        docs = self.repo.get_documents(eid)
        self.doc_table.setRowCount(0)
        for d in docs:
            row = self.doc_table.rowCount()
            self.doc_table.insertRow(row)
            check = self.checker.verify_document(d)
            for col, v in enumerate([d.original_filename, d.document_role, str(d.file_size), d.sha256[:16] + "…", check["status"]]):
                cell = QTableWidgetItem(v)
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, d.storage_relative_path)
                self.doc_table.setItem(row, col, cell)

        # Linked services
        links = self.db.conn.execute(
            "SELECT * FROM service_gr_links WHERE evidence_id=? ORDER BY created_at ASC", (eid,)
        ).fetchall()
        self.svc_table.setRowCount(0)
        for l in links:
            row = self.svc_table.rowCount()
            self.svc_table.insertRow(row)
            for col, v in enumerate([l["service_id"], l["relationship_type"], l["notes"] or "", l["created_at"]]):
                self.svc_table.setItem(row, col, QTableWidgetItem(v))

    def _open_add_gr_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Government Resolution")
        form = QFormLayout(dlg)
        ev_type = QComboBox()
        ev_type.addItems(["GR", "CIRCULAR", "NOTIFICATION", "CORRIGENDUM"])
        gr_num = QLineEdit()
        dept = QLineEdit()
        issue_date = QLineEdit()
        issue_date.setPlaceholderText("YYYY-MM-DD")
        url = QLineEdit()
        form.addRow("Type:", ev_type)
        form.addRow("GR Number:", gr_num)
        form.addRow("Issuing Department:", dept)
        form.addRow("Issue Date:", issue_date)
        form.addRow("Source URL:", url)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                self.gr_service.create_gr_with_initial_metadata(
                    evidence_type=ev_type.currentText(),
                    gr_number=gr_num.text().strip(),
                    issuing_department=dept.text().strip(),
                    issue_date=issue_date.text().strip(),
                    source_url=url.text().strip() or None,
                )
                self.refresh_list()
            except Exception as exc:
                QMessageBox.critical(self, "Error", str(exc))

    def _open_add_revision_dialog(self):
        if not self.current_evidence_id:
            return
        bundle = self.repo.get_evidence_with_latest_revision(self.current_evidence_id)
        rev = bundle["latest_revision"]
        dlg = QDialog(self)
        dlg.setWindowTitle("New Metadata Revision")
        form = QFormLayout(dlg)
        gr_num = QLineEdit(rev.gr_number)
        dept = QLineEdit(rev.issuing_department)
        issue_date = QLineEdit(rev.issue_date)
        reason = QLineEdit()
        reason.setPlaceholderText("Reason for metadata revision (required)")
        form.addRow("GR Number:", gr_num)
        form.addRow("Issuing Department:", dept)
        form.addRow("Issue Date:", issue_date)
        form.addRow("Change Reason:", reason)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                self.repo.add_metadata_revision(
                    evidence_id=self.current_evidence_id,
                    gr_number=gr_num.text().strip(),
                    issuing_department=dept.text().strip(),
                    issue_date=issue_date.text().strip(),
                    change_reason=reason.text().strip() or "Metadata update",
                )
                self._load_detail(self.current_evidence_id)
                self.refresh_list()
            except Exception as exc:
                QMessageBox.critical(self, "Error", str(exc))

    def _import_pdf(self):
        if not self.current_evidence_id:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import GR PDF", "", "PDF Files (*.pdf)")
        if not path:
            return
        try:
            self.importer.import_pdf(self.current_evidence_id, Path(path))
            self._load_detail(self.current_evidence_id)
        except Exception as exc:
            QMessageBox.critical(self, "Import Failed", str(exc))

    def _open_selected_pdf(self):
        items = self.doc_table.selectedItems()
        if not items:
            return
        rel = self.doc_table.item(items[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        try:
            full = self.storage.resolve_safe_path(rel)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(full)))
        except Exception as exc:
            QMessageBox.critical(self, "Error", str(exc))

    def _open_link_service_dialog(self):
        if not self.current_evidence_id:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Link Service to GR")
        form = QFormLayout(dlg)
        svc_id = QLineEdit()
        rel_type = QComboBox()
        rel_type.addItems(["CREATED_BY", "MODIFIED_BY", "IMPLEMENTS", "CLARIFIES"])
        notes = QLineEdit()
        form.addRow("Service ID:", svc_id)
        form.addRow("Relationship:", rel_type)
        form.addRow("Notes:", notes)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                self.repo.link_service(self.current_evidence_id, svc_id.text().strip(), rel_type.currentText(), notes.text().strip())
                self._load_detail(self.current_evidence_id)
            except Exception as exc:
                QMessageBox.critical(self, "Error", str(exc))

    def _unlink_selected_service(self):
        if not self.current_evidence_id:
            return
        items = self.svc_table.selectedItems()
        if not items:
            return
        row = items[0].row()
        svc_id = self.svc_table.item(row, 0).text()
        rel_type = self.svc_table.item(row, 1).text()
        self.repo.unlink_service(self.current_evidence_id, svc_id, rel_type, reason="Unlinked via GR Manager UI")
        self._load_detail(self.current_evidence_id)

    def _withdraw_current(self):
        if not self.current_evidence_id:
            return
        if QMessageBox.question(self, "Withdraw GR", "Mark this GR evidence as WITHDRAWN?") == QMessageBox.StandardButton.Yes:
            try:
                self.repo.withdraw_evidence(self.current_evidence_id, reason="Withdrawn via GR Manager UI")
                self._load_detail(self.current_evidence_id)
                self.refresh_list()
            except Exception as exc:
                QMessageBox.critical(self, "Error", str(exc))
