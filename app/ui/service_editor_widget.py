from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.domain.service_editor import (
    extract_structured_fields,
    merge_structured_fields,
)


class ServiceEditorWidget(QWidget):
    """Structured Service & Scheme Editor with Raw JSON fallback tab."""

    dirty_changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._original_payload: dict[str, Any] = {}
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)

        # Tab 1: Structured Editor inside a scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        form_root = QVBoxLayout(container)
        form_root.setContentsMargins(10, 10, 10, 10)
        form_root.setSpacing(10)

        # Basic Information
        basic_box = QGroupBox("Basic Information (English / मराठी)")
        basic_form = QFormLayout(basic_box)
        self.f_service_id = QLineEdit()
        self.f_service_id.setReadOnly(True)
        self.f_name_en = QLineEdit()
        self.f_name_mr = QLineEdit()
        self.f_category = QLineEdit()
        self.f_desc_en = QPlainTextEdit()
        self.f_desc_en.setMaximumHeight(70)
        self.f_desc_mr = QPlainTextEdit()
        self.f_desc_mr.setMaximumHeight(70)
        basic_form.addRow("Service ID:", self.f_service_id)
        basic_form.addRow("Service Name (EN):", self.f_name_en)
        basic_form.addRow("Service Name (MR):", self.f_name_mr)
        basic_form.addRow("Category:", self.f_category)
        basic_form.addRow("Description (EN):", self.f_desc_en)
        basic_form.addRow("Description (MR):", self.f_desc_mr)
        form_root.addWidget(basic_box)

        # Eligibility & Benefits
        elig_box = QGroupBox("Eligibility & Benefits")
        elig_form = QFormLayout(elig_box)
        self.f_beneficiary = QLineEdit()
        self.f_elig_conditions = QPlainTextEdit()
        self.f_elig_conditions.setMaximumHeight(70)
        self.f_financial_assistance = QLineEdit()
        elig_form.addRow("Beneficiary Type:", self.f_beneficiary)
        elig_form.addRow("Eligibility Conditions:", self.f_elig_conditions)
        elig_form.addRow("Financial Assistance:", self.f_financial_assistance)
        form_root.addWidget(elig_box)

        # Application Details
        app_box = QGroupBox("Application Details")
        app_form = QFormLayout(app_box)
        self.f_req_docs = QPlainTextEdit()
        self.f_req_docs.setMaximumHeight(70)
        self.f_req_docs.setPlaceholderText("One document per line")
        self.f_procedure = QPlainTextEdit()
        self.f_procedure.setMaximumHeight(70)
        self.f_url = QLineEdit()
        self.f_url.setPlaceholderText("https://...")
        app_form.addRow("Required Documents:", self.f_req_docs)
        app_form.addRow("Application Procedure:", self.f_procedure)
        app_form.addRow("Official URL:", self.f_url)
        form_root.addWidget(app_box)

        # Linked GR Evidence (read-only summary table in V2-G4)
        gr_box = QGroupBox("Linked GR Evidence")
        gr_lay = QVBoxLayout(gr_box)
        self.gr_table = QTableWidget(0, 4)
        self.gr_table.setHorizontalHeaderLabels(["GR Number", "Issue Date", "Relationship", "Status"])
        self.gr_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.gr_table.setMaximumHeight(150)
        gr_lay.addWidget(self.gr_table)
        form_root.addWidget(gr_box)

        form_root.addStretch()
        scroll.setWidget(container)
        self.tabs.addTab(scroll, "Structured Editor")

        # Tab 2: Raw JSON
        self.raw_json = QPlainTextEdit()
        self.raw_json.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.raw_json.setPlaceholderText("Select a service to view its complete JSON payload.")
        self.tabs.addTab(self.raw_json, "Raw JSON")

        # Connect change signals
        for w in (self.f_name_en, self.f_name_mr, self.f_category, self.f_beneficiary, self.f_financial_assistance, self.f_url):
            w.textChanged.connect(self._emit_dirty)
        for w in (self.f_desc_en, self.f_desc_mr, self.f_elig_conditions, self.f_req_docs, self.f_procedure, self.raw_json):
            w.textChanged.connect(self._emit_dirty)

    def _emit_dirty(self):
        self.dirty_changed.emit()

    def clear(self):
        self._original_payload = {}
        self.blockSignals(True)
        for w in (self.f_service_id, self.f_name_en, self.f_name_mr, self.f_category, self.f_beneficiary, self.f_financial_assistance, self.f_url):
            w.blockSignals(True)
            w.clear()
            w.blockSignals(False)
        for w in (self.f_desc_en, self.f_desc_mr, self.f_elig_conditions, self.f_req_docs, self.f_procedure, self.raw_json):
            w.blockSignals(True)
            w.clear()
            w.blockSignals(False)
        self.gr_table.setRowCount(0)
        self.blockSignals(False)

    def load_service(self, payload: dict[str, Any], linked_gr: list[dict[str, Any]] | None = None):
        self._original_payload = payload
        fields = extract_structured_fields(payload)
        mapping = [
            (self.f_service_id, fields["service_id"]),
            (self.f_name_en, fields["service_name_en"]),
            (self.f_name_mr, fields["service_name_mr"]),
            (self.f_category, fields["category"]),
            (self.f_beneficiary, fields["beneficiary_type"]),
            (self.f_financial_assistance, fields["financial_assistance"]),
            (self.f_url, fields["official_url"]),
        ]
        for widget, val in mapping:
            widget.blockSignals(True)
            widget.setText(val)
            widget.blockSignals(False)

        plain_mapping = [
            (self.f_desc_en, fields["description_en"]),
            (self.f_desc_mr, fields["description_mr"]),
            (self.f_elig_conditions, fields["eligibility_conditions"]),
            (self.f_req_docs, fields["required_documents"]),
            (self.f_procedure, fields["application_procedure"]),
            (self.raw_json, json.dumps(payload, ensure_ascii=False, indent=2)),
        ]
        for widget, val in plain_mapping:
            widget.blockSignals(True)
            widget.setPlainText(val)
            widget.blockSignals(False)

        self.gr_table.setRowCount(0)
        for item in linked_gr or []:
            row = self.gr_table.rowCount()
            self.gr_table.insertRow(row)
            rev = item.get("latest_revision")
            ev = item.get("evidence")
            link = item.get("link")
            vals = [
                rev.gr_number if rev else "—",
                rev.issue_date if rev else "—",
                link.relationship_type if link else "—",
                ev.record_status if ev else "—",
            ]
            for col, v in enumerate(vals):
                self.gr_table.setItem(row, col, QTableWidgetItem(v))

    def build_payload(self) -> dict[str, Any]:
        if self.tabs.currentIndex() == 1:
            payload = json.loads(self.raw_json.toPlainText())
            if not isinstance(payload, dict):
                raise ValueError("Service JSON must be an object.")
            return payload

        fields = {
            "service_id": self.f_service_id.text(),
            "service_name_en": self.f_name_en.text(),
            "service_name_mr": self.f_name_mr.text(),
            "category": self.f_category.text(),
            "description_en": self.f_desc_en.toPlainText(),
            "description_mr": self.f_desc_mr.toPlainText(),
            "beneficiary_type": self.f_beneficiary.text(),
            "eligibility_conditions": self.f_elig_conditions.toPlainText(),
            "financial_assistance": self.f_financial_assistance.text(),
            "required_documents": self.f_req_docs.toPlainText(),
            "application_procedure": self.f_procedure.toPlainText(),
            "official_url": self.f_url.text(),
        }
        return merge_structured_fields(self._original_payload, fields)
