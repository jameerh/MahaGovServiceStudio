from __future__ import annotations
import json, html, shutil
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (
    QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QLineEdit,
    QComboBox,QTreeWidget,QTreeWidgetItem,QSplitter,QTabWidget,QTextEdit,
    QMessageBox,QFileDialog,QTableWidget,QTableWidgetItem,QHeaderView,QFrame,
    QGroupBox,QFormLayout,QDialog,QDialogButtonBox,QStatusBar,QPlainTextEdit
)
from app.core.config import APP_NAME,APP_VERSION,user_data_dir,bundled_data_path
from app.core.database import Database
from app.core.repository import ServicesRepository
from app.repositories.gr_repository import GRRepository
from app.ui.gr_manager_widget import GRManagerWidget
from app.ui.service_editor_widget import ServiceEditorWidget
from app.ui.sync_widget import SyncWidget

class MainWindow(QMainWindow):
    def __init__(self, db: Database, repo: ServicesRepository):
        super().__init__(); self.db=db; self.repo=repo; self.gr_repo=GRRepository(db); self.current_record=None; self.dirty=False
        self.setWindowTitle(f"{APP_NAME} · Maharashtra Government Services Intelligence")
        self.resize(1500,920); self.setMinimumSize(1100,700)
        self._style(); self._menus(); self._build()
        self.refresh_dashboard(); self.populate_tree()
        self.statusBar().showMessage(f"Offline local database · {self.db.path}")

    def _style(self):
        self.setStyleSheet("""
        QMainWindow,QWidget { background:#f4f6fa; color:#182235; font-family:'Segoe UI'; font-size:10pt; }
        QFrame#Card,QGroupBox { background:white; border:1px solid #e1e7f0; border-radius:12px; }
        QGroupBox { margin-top:12px; padding:12px; font-weight:600; }
        QGroupBox::title { subcontrol-origin:margin; left:12px; padding:0 5px; }
        QPushButton { background:#173b66; color:white; border:0; border-radius:7px; padding:9px 14px; font-weight:600; }
        QPushButton:hover { background:#245487; }
        QPushButton[secondary="true"] { background:#e8eef6; color:#173b66; }
        QLineEdit,QComboBox,QPlainTextEdit,QTextEdit,QTreeWidget,QTableWidget {
          background:white; border:1px solid #dbe2ec; border-radius:7px; padding:7px; selection-background-color:#d9e9fb;
        }
        QHeaderView::section { background:#edf2f8; padding:8px; border:0; font-weight:600; }
        QTabWidget::pane { border:1px solid #dfe5ee; border-radius:10px; background:white; }
        QTabBar::tab { background:#e9eef5; padding:11px 18px; margin-right:3px; border-top-left-radius:7px; border-top-right-radius:7px; }
        QTabBar::tab:selected { background:white; color:#174a7e; font-weight:700; }
        QStatusBar { background:#e9eef5; color:#44546a; }
        """)
    def _menus(self):
        menu=self.menuBar().addMenu("&File")
        for label,slot in [("Import JSON…",self.import_json),("Export JSON…",self.export_json),("Create Backup…",self.create_backup)]:
            a=QAction(label,self); a.triggered.connect(slot); menu.addAction(a)
        menu.addSeparator(); a=QAction("Exit",self); a.triggered.connect(self.close); menu.addAction(a)
        tools=self.menuBar().addMenu("&Tools")
        a=QAction("Run Data Audit",self); a.triggered.connect(self.run_audit); tools.addAction(a)
        a=QAction("Refresh",self); a.triggered.connect(self.refresh_all); tools.addAction(a)
        helpm=self.menuBar().addMenu("&Help")
        a=QAction("About",self); a.triggered.connect(self.about); helpm.addAction(a)

    def _build(self):
        central=QWidget(); outer=QVBoxLayout(central); outer.setContentsMargins(22,18,22,16); outer.setSpacing(14)
        header=QHBoxLayout(); brand=QVBoxLayout()
        title=QLabel("Maharashtra Government Services"); title.setStyleSheet("font-size:23pt;font-weight:750;color:#142d4e")
        sub=QLabel("Intelligence Studio  ·  Offline-first desktop workspace"); sub.setStyleSheet("color:#66758a")
        brand.addWidget(title); brand.addWidget(sub); header.addLayout(brand); header.addStretch()
        self.db_badge=QLabel("● LOCAL DATABASE"); self.db_badge.setStyleSheet("color:#137a55;font-weight:700;background:#e1f5ec;padding:9px 13px;border-radius:12px")
        header.addWidget(self.db_badge); outer.addLayout(header)
        self.tabs=QTabWidget(); outer.addWidget(self.tabs,1)
        self.dashboard=QWidget(); self.tabs.addTab(self.dashboard,"Overview")
        self.explorer=QWidget(); self.tabs.addTab(self.explorer,"Service Explorer")
        self.gr_manager=GRManagerWidget(self.db); self.tabs.addTab(self.gr_manager,"GR Evidence Manager")
        self.sync_page=SyncWidget(self.db); self.tabs.addTab(self.sync_page,"Cloud Sync")
        self.audit_page=QWidget(); self.tabs.addTab(self.audit_page,"Data Quality")
        self._build_dashboard(); self._build_explorer(); self._build_audit()
        self.setCentralWidget(central); self.setStatusBar(QStatusBar())

    def _card(self,title,value,caption):
        box=QFrame(); box.setObjectName("Card"); lay=QVBoxLayout(box); lay.setContentsMargins(18,16,18,16)
        t=QLabel(title); t.setStyleSheet("color:#6b7b90;font-weight:600")
        v=QLabel(str(value)); v.setStyleSheet("font-size:25pt;font-weight:750;color:#173b66")
        c=QLabel(caption); c.setStyleSheet("color:#8190a4;font-size:9pt")
        lay.addWidget(t); lay.addWidget(v); lay.addWidget(c); return box,v
    def _build_dashboard(self):
        lay=QVBoxLayout(self.dashboard); lay.setContentsMargins(16,16,16,16); lay.setSpacing(14)
        self.kpi_values={}
        row=QHBoxLayout()
        for key,title,cap in [("portal","Portals","Official service entry points"),("department","Departments","Indexed department records"),("service","Services","Searchable service records"),("events","Audit events","Local change history")]:
            card,val=self._card(title,"—",cap); self.kpi_values[key]=val; row.addWidget(card)
        lay.addLayout(row)
        split=QSplitter(Qt.Orientation.Horizontal)
        left=QGroupBox("Workspace status"); ll=QVBoxLayout(left)
        self.health_label=QLabel(); self.health_label.setWordWrap(True); ll.addWidget(self.health_label); ll.addStretch()
        btn=QPushButton("Run data quality audit"); btn.clicked.connect(self.run_audit); ll.addWidget(btn)
        right=QGroupBox("Getting started"); rl=QVBoxLayout(right)
        for text in ["1. Search the service tree using English or Marathi keywords.","2. Select a service to inspect its full source JSON.","3. Edit a service JSON record and save it to the local database.","4. Export JSON to publish or transfer an approved dataset.","5. Create regular backups before large data changes."]:
            lab=QLabel(text); lab.setWordWrap(True); lab.setStyleSheet("padding:9px;color:#42536a"); rl.addWidget(lab)
        rl.addStretch(); split.addWidget(left); split.addWidget(right); lay.addWidget(split,1)
        self.source_label=QLabel(); self.source_label.setStyleSheet("color:#738196"); lay.addWidget(self.source_label)

    def _build_explorer(self):
        lay=QVBoxLayout(self.explorer); lay.setContentsMargins(12,12,12,12)
        toolbar=QHBoxLayout(); self.search_box=QLineEdit(); self.search_box.setPlaceholderText("Search service, department, portal, Marathi/English keywords…")
        self.search_box.returnPressed.connect(self.search_records)
        self.kind_filter=QComboBox(); self.kind_filter.addItems(["All records","Services","Departments","Portals"])
        go=QPushButton("Search"); go.clicked.connect(self.search_records)
        reset=QPushButton("Show tree"); reset.setProperty("secondary",True); reset.clicked.connect(self.populate_tree)
        toolbar.addWidget(self.search_box,1); toolbar.addWidget(self.kind_filter); toolbar.addWidget(go); toolbar.addWidget(reset); lay.addLayout(toolbar)
        split=QSplitter(Qt.Orientation.Horizontal)
        self.tree=QTreeWidget(); self.tree.setHeaderLabels(["Portal / Department / Service"]); self.tree.setUniformRowHeights(True)
        self.tree.itemSelectionChanged.connect(self.selection_changed); split.addWidget(self.tree)
        detail=QWidget(); dl=QVBoxLayout(detail); self.detail_title=QLabel("Select a service"); self.detail_title.setStyleSheet("font-size:16pt;font-weight:700;color:#173b66")
        self.detail_meta=QLabel("The original record is retained in the local SQLite database."); self.detail_meta.setWordWrap(True)
        self.editor=ServiceEditorWidget()
        self.editor.dirty_changed.connect(self._mark_dirty)
        actions=QHBoxLayout(); self.save_btn=QPushButton("Save service changes"); self.save_btn.clicked.connect(self.save_service); self.save_btn.setEnabled(False)
        copy_btn=QPushButton("Copy JSON"); copy_btn.setProperty("secondary",True); copy_btn.clicked.connect(lambda: self.editor.raw_json.selectAll() or self.editor.raw_json.copy())
        actions.addWidget(self.save_btn); actions.addWidget(copy_btn); actions.addStretch()
        dl.addWidget(self.detail_title); dl.addWidget(self.detail_meta); dl.addWidget(self.editor,1); dl.addLayout(actions)
        split.addWidget(detail); split.setSizes([430,900]); lay.addWidget(split,1)

    def _build_audit(self):
        lay=QVBoxLayout(self.audit_page); lay.setContentsMargins(14,14,14,14)
        top=QHBoxLayout(); self.audit_summary=QLabel("Run an audit to inspect the imported master dataset."); run=QPushButton("Run audit now"); run.clicked.connect(self.run_audit)
        top.addWidget(self.audit_summary,1); top.addWidget(run); lay.addLayout(top)
        self.issues=QTableWidget(0,3); self.issues.setHorizontalHeaderLabels(["Severity","Issue","Record"]); self.issues.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch); self.issues.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.ResizeToContents); lay.addWidget(self.issues,1)

    def _mark_dirty(self):
        if self.current_record:
            self.dirty=True; self.save_btn.setEnabled(True)
    def _confirm_discard(self):
        if not self.dirty: return True
        ans=QMessageBox.question(self,"Unsaved changes","Discard unsaved editor changes?",QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No)
        return ans==QMessageBox.StandardButton.Yes
    def populate_tree(self):
        if not self._confirm_discard(): return
        self.current_record=None; self.dirty=False; self.save_btn.setEnabled(False); self.editor.clear()
        self.tree.clear()
        doc=self.db.load_document()
        for portal in doc.get("portals",[]):
            p=QTreeWidgetItem([portal.get("portal_name_en","Portal")]); p.setData(0,Qt.ItemDataRole.UserRole,("portal",portal.get("portal_id"))); self.tree.addTopLevelItem(p)
            for dept in portal.get("departments",[]):
                d=QTreeWidgetItem([dept.get("department_name_en","Department")]); d.setData(0,Qt.ItemDataRole.UserRole,("department",dept.get("department_id"))); p.addChild(d)
                for sub in dept.get("sub_departments",[]):
                    s=QTreeWidgetItem([sub.get("sub_department_name_en","Sub-department")]); d.addChild(s)
                    for service in sub.get("services",[]):
                        v=QTreeWidgetItem([f'{service.get("service_name_en","Service")}  ·  {service.get("service_id","")}'])
                        v.setData(0,Qt.ItemDataRole.UserRole,("service",service.get("service_id"))); s.addChild(v)
        self.tree.expandToDepth(1); self.statusBar().showMessage("Master tree loaded from local database.")

    def search_records(self):
        if not self._confirm_discard(): return
        q=self.search_box.text().strip(); filt=self.kind_filter.currentText()
        kind={"Services":"service","Departments":"department","Portals":"portal"}.get(filt)
        rows=self.repo.search(q,kind)
        self.current_record=None; self.dirty=False; self.save_btn.setEnabled(False); self.tree.clear(); self.editor.clear()
        for row in rows:
            item=QTreeWidgetItem([f'{row["name_en"]}  ·  {row["record_id"]}'])
            item.setData(0,Qt.ItemDataRole.UserRole,(row["kind"],row["record_id"]))
            self.tree.addTopLevelItem(item)
        self.statusBar().showMessage(f"{len(rows)} matching records (maximum 3,000).")

    def selection_changed(self):
        items=self.tree.selectedItems()
        if not items: return
        if not self._confirm_discard():
            self.tree.blockSignals(True); self.tree.clearSelection(); self.tree.blockSignals(False); return
        ctx=items[0].data(0,Qt.ItemDataRole.UserRole)
        if not ctx or ctx[0]!="service":
            self.current_record=None; self.save_btn.setEnabled(False); self.editor.clear()
            self.detail_title.setText(items[0].text(0)); self.detail_meta.setText("Select an individual service to inspect or edit its record.")
            return
        row=self.db.get_record("service",ctx[1])
        if not row: return
        self.current_record=ctx[1]; self.dirty=False; self.save_btn.setEnabled(False)
        self.detail_title.setText(row["name_en"] or ctx[1])
        self.detail_meta.setText(f'ID: {ctx[1]}   |   Marathi: {row["name_mr"] or "Not supplied"}   |   Revision: {row["revision"]}')
        self.editor.load_service(json.loads(row["payload_json"]), self.gr_repo.get_evidence_for_service(ctx[1]))

    def save_service(self):
        if not self.current_record: return
        try:
            payload=self.editor.build_payload()
            self.db.update_service(self.current_record,payload)
            self.dirty=False; self.save_btn.setEnabled(False); self.refresh_dashboard()
            QMessageBox.information(self,"Saved","Service changes saved to local SQLite. A sync-outbox operation was recorded for future cloud sync.")
            self.search_records() if self.search_box.text().strip() else self.populate_tree()
        except Exception as exc: QMessageBox.critical(self,"Save failed",str(exc))

    def refresh_dashboard(self):
        s=self.repo.dashboard(); counts=s["stats"]["counts"]
        for k in ("portal","department","service"): self.kpi_values[k].setText(str(counts.get(k,0)))
        self.kpi_values["events"].setText(str(s["stats"]["events"]))
        audit=s["audit"]; critical=sum(1 for x in audit["issues"] if x["severity"]=="critical")
        self.health_label.setText(f'<b>SQLite integrity:</b> {s["stats"]["integrity"]}<br><br><b>Structural validation:</b> {"PASS" if audit["valid"] else "FAIL"}<br><b>Audit findings:</b> {len(audit["issues"])}<br><b>Critical findings:</b> {critical}<br><br><b>Device identity:</b><br>{self.db.device_id}')
        src=s["source"]; self.source_label.setText(f'Source: {src["source_name"]} · Schema {src["schema_version"]} · Imported {src["imported_at"]} · SHA-256 {src["source_sha256"][:18]}…')
    def run_audit(self):
        audit=self.repo.audit(); self.issues.setRowCount(0)
        for issue in audit["issues"]:
            row=self.issues.rowCount(); self.issues.insertRow(row)
            vals=[issue["severity"].upper(),issue["message"],""]
            for col,val in enumerate(vals): self.issues.setItem(row,col,QTableWidgetItem(val))
        self.audit_summary.setText(f'{len(audit["issues"])} findings · {"STRUCTURE PASS" if audit["valid"] else "STRUCTURE FAIL"}')
        self.tabs.setCurrentWidget(self.audit_page)
    def refresh_all(self): self.refresh_dashboard(); self.populate_tree(); self.run_audit()
    def import_json(self):
        path,_=QFileDialog.getOpenFileName(self,"Import Maharashtra master JSON","","JSON files (*.json)")
        if not path:return
        if QMessageBox.question(self,"Replace local master?","Import replaces the current local master dataset. A backup is strongly recommended. Continue?")!=QMessageBox.StandardButton.Yes:return
        try:
            doc=json.loads(Path(path).read_text(encoding="utf-8")); result=self.db.import_document(doc,Path(path).name)
            self.refresh_all(); QMessageBox.information(self,"Import complete",f'Indexed {result["indexed_records"]} records. SHA-256: {result["sha256"]}')
        except Exception as exc: QMessageBox.critical(self,"Import failed",str(exc))
    def export_json(self):
        path,_=QFileDialog.getSaveFileName(self,"Export master JSON","maharashtra_services_master_export.json","JSON files (*.json)")
        if path:
            try:self.db.export_document(Path(path)); QMessageBox.information(self,"Export complete",f"Exported full source-compatible JSON to:\n{path}")
            except Exception as exc: QMessageBox.critical(self,"Export failed",str(exc))
    def create_backup(self):
        default=user_data_dir()/"backups"/f'mahagov_backup_{datetime.now():%Y%m%d_%H%M%S}.sqlite3'
        path,_=QFileDialog.getSaveFileName(self,"Create SQLite backup",str(default),"SQLite database (*.sqlite3)")
        if path:
            try:
                result=self.db.backup(Path(path)); QMessageBox.information(self,"Backup complete",f'Backup created.\nSHA-256: {result["sha256"]}')
            except Exception as exc: QMessageBox.critical(self,"Backup failed",str(exc))
    def about(self):
        QMessageBox.about(self,"About",f"{APP_NAME} {APP_VERSION}\n\nOffline-first Maharashtra government services reference studio.\n\nNo citizen personal data is collected or uploaded.")
    def closeEvent(self,event):
        if self._confirm_discard(): event.accept()
        else:event.ignore()
