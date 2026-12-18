from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.database import Database
from app.services.sync_client import CloudSyncClient, HttpxSyncTransport


class _SyncWorker(QThread):
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, client: CloudSyncClient, username: str, password: str):
        super().__init__()
        self.client = client
        self.username = username
        self.password = password

    def run(self):
        try:
            if not self.client.access_token and self.username:
                self.client.login(self.username, self.password)
            res = self.client.sync_now()
            self.finished_ok.emit(res)
        except Exception as exc:
            self.failed.emit(str(exc))


class SyncWidget(QWidget):
    """Sync Status Dashboard and Manual Conflict Resolution UI."""

    def __init__(self, db: Database, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self.worker: _SyncWorker | None = None
        self._build_ui()
        self.refresh_status()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # KPI Row
        kpi = QHBoxLayout()
        self.lbl_pending = QLabel("Pending: 0")
        self.lbl_synced = QLabel("Synced: 0")
        self.lbl_conflicts = QLabel("Conflicts: 0")
        self.lbl_last_sync = QLabel("Last Sync: Never")
        for lbl in (self.lbl_pending, self.lbl_synced, self.lbl_conflicts, self.lbl_last_sync):
            lbl.setStyleSheet("background:white;border:1px solid #e1e7f0;border-radius:8px;padding:8px 14px;font-weight:700;color:#173b66;")
            kpi.addWidget(lbl)
        kpi.addStretch()
        root.addLayout(kpi)

        # Connection bar
        conn_box = QGroupBox("Cloud Connection (Optional — Offline-First)")
        cl = QHBoxLayout(conn_box)
        self.url_input = QLineEdit("http://127.0.0.1:8000")
        self.user_input = QLineEdit()
        self.user_input.setPlaceholderText("Username")
        self.pass_input = QLineEdit()
        self.pass_input.setPlaceholderText("Password")
        self.pass_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.sync_btn = QPushButton("Sync Now")
        self.sync_btn.clicked.connect(self._start_sync)
        for w in (self.url_input, self.user_input, self.pass_input, self.sync_btn):
            cl.addWidget(w)
        root.addWidget(conn_box)

        # Conflicts table
        conf_box = QGroupBox("Open Sync Conflicts")
        cfl = QVBoxLayout(conf_box)
        self.conf_table = QTableWidget(0, 4)
        self.conf_table.setHorizontalHeaderLabels(["Conflict ID", "Entity", "Detected At", "Status"])
        self.conf_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        cfl.addWidget(self.conf_table)

        btn_row = QHBoxLayout()
        keep_local = QPushButton("Keep Local")
        keep_local.clicked.connect(lambda: self._resolve("RESOLVED_LOCAL"))
        accept_remote = QPushButton("Accept Remote")
        accept_remote.setProperty("secondary", True)
        accept_remote.clicked.connect(lambda: self._resolve("RESOLVED_REMOTE"))
        btn_row.addWidget(keep_local)
        btn_row.addWidget(accept_remote)
        btn_row.addStretch()
        cfl.addLayout(btn_row)
        root.addWidget(conf_box, 1)

    def refresh_status(self):
        pending = self.db.conn.execute("SELECT COUNT(*) FROM sync_outbox WHERE sync_state='PENDING'").fetchone()[0]
        synced = self.db.conn.execute("SELECT COUNT(*) FROM sync_outbox WHERE sync_state='SYNCED'").fetchone()[0]
        conflicts = self.db.conn.execute("SELECT COUNT(*) FROM sync_conflicts WHERE resolution_state='OPEN'").fetchone()[0]
        state = self.db.conn.execute("SELECT last_sync_at FROM sync_state WHERE id=1").fetchone()
        last = state["last_sync_at"] if state and state["last_sync_at"] else "Never"

        self.lbl_pending.setText(f"Pending: {pending}")
        self.lbl_synced.setText(f"Synced: {synced}")
        self.lbl_conflicts.setText(f"Conflicts: {conflicts}")
        self.lbl_last_sync.setText(f"Last Sync: {last}")

        rows = self.db.conn.execute(
            "SELECT conflict_id, entity_kind, entity_id, detected_at, resolution_state FROM sync_conflicts WHERE resolution_state='OPEN' ORDER BY detected_at DESC"
        ).fetchall()
        self.conf_table.setRowCount(0)
        for r in rows:
            row = self.conf_table.rowCount()
            self.conf_table.insertRow(row)
            vals = [r["conflict_id"], f"{r['entity_kind']}:{r['entity_id']}", r["detected_at"], r["resolution_state"]]
            for col, v in enumerate(vals):
                self.conf_table.setItem(row, col, QTableWidgetItem(v))

    def _start_sync(self):
        self.sync_btn.setEnabled(False)
        client = CloudSyncClient(self.db, HttpxSyncTransport(self.url_input.text().strip()))
        self.worker = _SyncWorker(client, self.user_input.text().strip(), self.pass_input.text())
        self.worker.finished_ok.connect(self._on_sync_ok)
        self.worker.failed.connect(self._on_sync_err)
        self.worker.start()

    def _on_sync_ok(self, res: dict):
        self.sync_btn.setEnabled(True)
        self.refresh_status()
        QMessageBox.information(self, "Sync Complete", f"Pushed: {res['pushed']}, Synced: {res['synced']}, Conflicts: {res['conflicts']}, Pulled: {res['pulled']}")

    def _on_sync_err(self, err: str):
        self.sync_btn.setEnabled(True)
        QMessageBox.warning(self, "Sync Error", err)

    def _resolve(self, resolution: str):
        items = self.conf_table.selectedItems()
        if not items:
            return
        cid = self.conf_table.item(items[0].row(), 0).text()
        client = CloudSyncClient(self.db, HttpxSyncTransport(self.url_input.text().strip()))
        client.resolve_conflict(cid, resolution)
        self.refresh_status()
