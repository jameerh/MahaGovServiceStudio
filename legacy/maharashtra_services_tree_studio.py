#!/usr/bin/env python3
"""
Maharashtra Government Services JSON Tree Studio v2.0 (PySide6)
===============================================================
Expert desktop GUI for analyzing, editing (full CRUD), auditing,
reparenting, bulk-updating, and performing Complete + Selective
Import/Export on `maharashtra_gov_services_master_tree_2026.json`.

Key v2.0 Upgrades:
  - Interactive draggable column dividers on EVERY Tree & Table
  - Full Service Name visibility: Horizontal Scroll + Auto-Fit + Word-Wrap Toggle + Tooltips
  - Tree Language Mode switcher: English / मराठी / Bilingual (EN + मराठी)
  - Unsaved Node-Edit Guard when switching tree selection
  - Reparent / Move Node across Portals, Departments, and Sub-Departments
  - One-click WhatsApp / Customer Counter Checklist Copy (EN + मराठी)
  - Bulk Edit checked services (Fee, RTS Days, Officer)
  - Full Schema & Broken Prerequisite Validator
  - Persistent UI Layout & Column Widths via QSettings (saveState/restoreState)
  - Clean Light & Dark Theme Switcher + Silenced Qt Devanagari Font Warnings

Requirements:
    pip install PySide6

Run:
    python maharashtra_services_tree_studio.py
"""

from __future__ import annotations

import copy
import csv
import html
import json
import os
import re
import sys
import webbrowser
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# Silence harmless Qt Devanagari font-fallback probe warnings on Windows
os.environ.setdefault("QT_LOGGING_RULES", "qt.text.font.db=false")

try:
    from PySide6.QtCore import Qt, QByteArray, QSettings, QSignalBlocker
    from PySide6.QtGui import QAction, QColor, QFont, QKeySequence, QPalette, QShortcut
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QApplication,
        QCheckBox,
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QDoubleSpinBox,
        QFileDialog,
        QFormLayout,
        QFrame,
        QGridLayout,
        QGroupBox,
        QHBoxLayout,
        QHeaderView,
        QInputDialog,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QMainWindow,
        QMenu,
        QMessageBox,
        QPlainTextEdit,
        QPushButton,
        QRadioButton,
        QScrollArea,
        QSpinBox,
        QSplitter,
        QStackedWidget,
        QStatusBar,
        QTableWidget,
        QTableWidgetItem,
        QTabWidget,
        QTextBrowser,
        QTextEdit,
        QToolBar,
        QTreeWidget,
        QTreeWidgetItem,
        QVBoxLayout,
        QWidget,
    )
    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


DEFAULT_FILENAME = "maharashtra_gov_services_master_tree_2026.json"
VALID_DOC_RULES = ["MANDATORY_ALL", "ANY_ONE_OF", "ANY_TWO_OF", "CONDITIONAL"]
APP_ORG = "MaharashtraServicesStudio"
APP_NAME = "ServicesTreeStudioV2"


# =============================================================================
# 1. PURE-PYTHON DATA ENGINE
# =============================================================================
class TreeDataEngine:
    """Stateless helpers for schema-compliant tree operations, analytics, validation, and I/O."""

    @staticmethod
    def create_empty_document() -> Dict[str, Any]:
        today = datetime.now().strftime("%Y-%m-%d")
        return {
            "schema_version": "2.0.0",
            "last_updated": today,
            "region": "Maharashtra, India",
            "intended_use": [
                "Citizen Self-Service Web App / QR Counter Checklists",
                "Aaple Sarkar Seva Kendra / CSC / Maha e-Seva Operations",
            ],
            "document_rule_legend": {
                "MANDATORY_ALL": "Every document listed in the group is strictly required.",
                "ANY_ONE_OF": "Applicant must provide ANY 1 valid document from the listed options.",
                "ANY_TWO_OF": "Applicant must provide ANY 2 valid documents from the listed options.",
                "CONDITIONAL": "Required only if the applicant meets the specified condition.",
            },
            "video_curation_policy": {
                "minimum_views_threshold": 50000,
                "policy_summary": "Only verified YouTube tutorials meeting view threshold are included.",
                "top_verified_channels": [],
            },
            "global_technical_upload_specs": {},
            "portals": [],
        }

    @staticmethod
    def load_json(filepath: str) -> Dict[str, Any]:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "portals" not in data or not isinstance(data["portals"], list):
            raise ValueError("Invalid JSON schema: expected a root object containing a 'portals' list.")
        return data

    @staticmethod
    def save_json(data: Dict[str, Any], filepath: str) -> None:
        data["last_updated"] = datetime.now().strftime("%Y-%m-%d")
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    @staticmethod
    def create_local_backup(data: Dict[str, Any], source_filepath: Optional[str]) -> str:
        base_dir = Path(source_filepath).parent if source_filepath else Path.cwd()
        backup_dir = base_dir / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(source_filepath).stem if source_filepath else "maharashtra_services"
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = backup_dir / f"{stem}_backup_{ts}.json"
        with open(backup_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return str(backup_path)

    @staticmethod
    def slugify_id(prefix: str, text: str, existing_ids: Set[str]) -> str:
        clean = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
        if not clean:
            clean = "item"
        base = f"{prefix}_{clean}" if prefix and not clean.startswith(prefix) else clean
        candidate = base
        idx = 2
        while candidate in existing_ids:
            candidate = f"{base}_{idx}"
            idx += 1
        return candidate

    @staticmethod
    def collect_all_ids(data: Dict[str, Any]) -> Dict[str, Set[str]]:
        ids: Dict[str, Set[str]] = {
            "portal": set(),
            "department": set(),
            "sub_department": set(),
            "service": set(),
        }
        for p in data.get("portals", []):
            if p.get("portal_id"):
                ids["portal"].add(p["portal_id"])
            for d in p.get("departments", []):
                if d.get("department_id"):
                    ids["department"].add(d["department_id"])
                for sd in d.get("sub_departments", []):
                    if sd.get("sub_department_id"):
                        ids["sub_department"].add(sd["sub_department_id"])
                    for s in sd.get("services", []):
                        if s.get("service_id"):
                            ids["service"].add(s["service_id"])
        return ids

    @staticmethod
    def collect_all_services_flat(
        data: Dict[str, Any]
    ) -> List[Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]]]:
        rows = []
        for p in data.get("portals", []):
            for d in p.get("departments", []):
                for sd in d.get("sub_departments", []):
                    for s in sd.get("services", []):
                        rows.append((p, d, sd, s))
        return rows

    @staticmethod
    def format_doc_group(
        name_en: str,
        name_mr: str,
        rule: str,
        documents: List[str],
        min_required: Optional[int] = None,
        condition: str = "",
        notes: str = "",
    ) -> Dict[str, Any]:
        docs = [d.strip() for d in documents if d.strip()]
        total = len(docs)
        if rule == "MANDATORY_ALL":
            min_req = total
            rule_disp = f"All {total} document(s) mandatory"
        elif rule == "ANY_ONE_OF":
            min_req = 1
            rule_disp = f"Any 1 out of {total} documents"
        elif rule == "ANY_TWO_OF":
            min_req = min(2, total) if total else 2
            rule_disp = f"Any 2 out of {total} documents"
        elif rule == "CONDITIONAL":
            min_req = min_required if min_required is not None else 1
            cond_txt = condition.strip() or "Applicable under specific condition"
            rule_disp = f"Conditional ({cond_txt}): {min_req} of {total}"
        else:
            min_req = min_required if min_required is not None else 1
            rule_disp = rule

        group: Dict[str, Any] = {
            "group_name_en": name_en.strip(),
            "group_name_mr": name_mr.strip(),
            "rule": rule,
            "total_options": total,
            "min_required": min_req,
            "rule_display": rule_disp,
        }
        if rule == "CONDITIONAL" and condition.strip():
            group["condition"] = condition.strip()
        if notes.strip():
            group["notes"] = notes.strip()
        group["documents"] = docs
        return group

    @staticmethod
    def new_portal_template(existing_ids: Set[str], name_en: str = "New Portal") -> Dict[str, Any]:
        return {
            "portal_id": TreeDataEngine.slugify_id("portal", name_en, existing_ids),
            "portal_name_en": name_en,
            "portal_name_mr": "",
            "official_url": "https://",
            "level": "State (Maharashtra)",
            "helpline": "",
            "departments": [],
        }

    @staticmethod
    def new_department_template(existing_ids: Set[str], name_en: str = "New Department") -> Dict[str, Any]:
        return {
            "department_id": TreeDataEngine.slugify_id("dept", name_en, existing_ids),
            "department_name_en": name_en,
            "department_name_mr": "",
            "sub_departments": [],
        }

    @staticmethod
    def new_sub_department_template(existing_ids: Set[str], name_en: str = "New Sub-Department") -> Dict[str, Any]:
        return {
            "sub_department_id": TreeDataEngine.slugify_id("sub", name_en, existing_ids),
            "sub_department_name_en": name_en,
            "sub_department_name_mr": "",
            "services": [],
        }

    @staticmethod
    def new_service_template(existing_ids: Set[str], name_en: str = "New Service") -> Dict[str, Any]:
        return {
            "service_id": TreeDataEngine.slugify_id("svc", name_en, existing_ids),
            "service_name_en": name_en,
            "service_name_mr": "",
            "rts_time_limit_days": 15,
            "govt_fee_inr": 0.0,
            "designated_officer": "",
            "validity": "",
            "prerequisite_services": [],
            "navigation_tree_steps": ["1. Open portal and login"],
            "doc_list": [],
            "reference_links": {"youtube": []},
            "common_rejection_reasons": [],
            "pro_tips": [],
        }

    @staticmethod
    def format_whatsapp_checklist(
        service: Dict[str, Any],
        portal: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Generates a clean WhatsApp / counter customer checklist in English + Marathi."""
        lines = []
        name_en = service.get("service_name_en", "")
        name_mr = service.get("service_name_mr", "")
        lines.append(f"📋 *{name_en}*")
        if name_mr:
            lines.append(f"*{name_mr}*")
        if portal:
            lines.append(f"🌐 Portal: {portal.get('portal_name_en', '')}")
        url = service.get("official_direct_url") or (portal.get("official_url", "") if portal else "")
        if url:
            lines.append(f"🔗 Link: {url}")

        fee = float(service.get("govt_fee_inr", 0) or 0)
        fee_txt = "FREE (₹0)" if fee == 0 else f"₹{fee:g}"
        rts = service.get("rts_time_limit_days", "—")
        lines.append(f"💰 Govt Fee: {fee_txt}  |  ⏱ Time Limit: {rts} days")
        if service.get("designated_officer"):
            lines.append(f"👤 Officer: {service['designated_officer']}")
        lines.append("")
        lines.append("📑 *Required Documents (आवश्यक कागदपत्रे):*")

        for idx, dg in enumerate(service.get("doc_list", []), 1):
            g_en = dg.get("group_name_en", "")
            g_mr = dg.get("group_name_mr", "")
            rule = dg.get("rule_display", dg.get("rule", ""))
            title = f"{g_en} ({g_mr})" if g_mr else g_en
            lines.append(f"\n{idx}. *{title}* — _[{rule}]_")
            for doc in dg.get("documents", []):
                lines.append(f"   • {doc}")

        vids = service.get("reference_links", {}).get("youtube", []) if isinstance(service.get("reference_links"), dict) else []
        if vids:
            top = max(vids, key=lambda x: int(x.get("views_verified", 0) or 0))
            lines.append("")
            lines.append(f"🎬 *Tutorial Guide ({top.get('channel', 'YouTube')}):*")
            lines.append(top.get("url", ""))

        if service.get("pro_tips"):
            lines.append("")
            lines.append("💡 *Important Notes:*")
            for tip in service["pro_tips"]:
                lines.append(f"   ✓ {tip}")

        return "\n".join(lines)

    @staticmethod
    def bulk_update_services(
        data: Dict[str, Any],
        service_ids: Set[str],
        govt_fee_inr: Optional[float] = None,
        rts_time_limit_days: Optional[int] = None,
        designated_officer: Optional[str] = None,
        validity: Optional[str] = None,
    ) -> int:
        updated = 0
        for _, _, _, s in TreeDataEngine.collect_all_services_flat(data):
            if s.get("service_id") not in service_ids:
                continue
            if govt_fee_inr is not None:
                s["govt_fee_inr"] = round(float(govt_fee_inr), 2)
            if rts_time_limit_days is not None:
                s["rts_time_limit_days"] = int(rts_time_limit_days)
            if designated_officer is not None:
                s["designated_officer"] = designated_officer.strip()
            if validity is not None:
                s["validity"] = validity.strip()
            updated += 1
        return updated

    @staticmethod
    def compute_analytics(data: Dict[str, Any]) -> Dict[str, Any]:
        portals = data.get("portals", [])
        min_views = (
            data.get("video_curation_policy", {}).get("minimum_views_threshold", 50000)
            if isinstance(data.get("video_curation_policy"), dict)
            else 50000
        )

        all_ids = TreeDataEngine.collect_all_ids(data)
        valid_service_ids = all_ids["service"]

        total_depts = 0
        total_subdepts = 0
        total_services = 0
        total_doc_groups = 0
        total_docs_listed = 0
        total_yt_videos = 0
        services_with_yt = 0
        free_services = 0
        paid_services = 0
        fees: List[float] = []
        rts_days_list: List[int] = []
        rule_counts: Counter = Counter()
        portal_breakdown: List[Dict[str, Any]] = []
        audit_issues: List[Dict[str, Any]] = []
        seen_service_ids: Counter = Counter()

        for p in portals:
            p_depts = p.get("departments", [])
            p_sub_cnt = 0
            p_svc_cnt = 0
            p_doc_grp_cnt = 0
            p_yt_svc_cnt = 0
            p_rts: List[int] = []

            total_depts += len(p_depts)
            for d in p_depts:
                subs = d.get("sub_departments", [])
                total_subdepts += len(subs)
                p_sub_cnt += len(subs)
                for sd in subs:
                    svcs = sd.get("services", [])
                    total_services += len(svcs)
                    p_svc_cnt += len(svcs)
                    for s in svcs:
                        sid = s.get("service_id", "")
                        sname = s.get("service_name_en", "(Unnamed)")
                        seen_service_ids[sid] += 1

                        fee = float(s.get("govt_fee_inr", 0.0) or 0.0)
                        fees.append(fee)
                        if fee == 0:
                            free_services += 1
                        else:
                            paid_services += 1

                        rts = s.get("rts_time_limit_days")
                        if isinstance(rts, (int, float)):
                            rts_days_list.append(int(rts))
                            p_rts.append(int(rts))

                        # Check broken prerequisite references
                        for pre in s.get("prerequisite_services", []):
                            if pre not in valid_service_ids:
                                audit_issues.append({
                                    "severity": "High",
                                    "service_id": sid,
                                    "service_name": sname,
                                    "portal": p.get("portal_name_en", ""),
                                    "issue": f"Broken prerequisite reference: '{pre}' not found",
                                })

                        dgroups = s.get("doc_list", [])
                        total_doc_groups += len(dgroups)
                        p_doc_grp_cnt += len(dgroups)
                        if not dgroups:
                            audit_issues.append({
                                "severity": "High",
                                "service_id": sid,
                                "service_name": sname,
                                "portal": p.get("portal_name_en", ""),
                                "issue": "No document groups defined in doc_list",
                            })
                        for dg in dgroups:
                            rule_counts[dg.get("rule", "UNKNOWN")] += 1
                            docs = dg.get("documents", [])
                            total_docs_listed += len(docs)
                            if dg.get("total_options") != len(docs):
                                audit_issues.append({
                                    "severity": "Warning",
                                    "service_id": sid,
                                    "service_name": sname,
                                    "portal": p.get("portal_name_en", ""),
                                    "issue": f"Doc group '{dg.get('group_name_en', '')}' total_options mismatch ({dg.get('total_options')} vs {len(docs)})",
                                })

                        vids = s.get("reference_links", {}).get("youtube", []) if isinstance(s.get("reference_links"), dict) else []
                        if vids:
                            services_with_yt += 1
                            p_yt_svc_cnt += 1
                            total_yt_videos += len(vids)
                            for v in vids:
                                views = int(v.get("views_verified", 0) or 0)
                                vurl = (v.get("url") or "").strip()
                                if not vurl.startswith(("http://", "https://")):
                                    audit_issues.append({
                                        "severity": "High",
                                        "service_id": sid,
                                        "service_name": sname,
                                        "portal": p.get("portal_name_en", ""),
                                        "issue": f"Malformed YouTube URL: {vurl}",
                                    })
                                if views < min_views:
                                    audit_issues.append({
                                        "severity": "Warning",
                                        "service_id": sid,
                                        "service_name": sname,
                                        "portal": p.get("portal_name_en", ""),
                                        "issue": f"YouTube video below {min_views:,} views ({views:,}): {v.get('channel', '')}",
                                    })
                        else:
                            audit_issues.append({
                                "severity": "Info",
                                "service_id": sid,
                                "service_name": sname,
                                "portal": p.get("portal_name_en", ""),
                                "issue": "Missing YouTube tutorial link",
                            })

                        if not (s.get("service_name_mr") or "").strip():
                            audit_issues.append({
                                "severity": "Warning",
                                "service_id": sid,
                                "service_name": sname,
                                "portal": p.get("portal_name_en", ""),
                                "issue": "Missing Marathi translation (service_name_mr)",
                            })
                        if not s.get("navigation_tree_steps"):
                            audit_issues.append({
                                "severity": "Warning",
                                "service_id": sid,
                                "service_name": sname,
                                "portal": p.get("portal_name_en", ""),
                                "issue": "No navigation steps defined",
                            })

            yt_pct = (p_yt_svc_cnt / p_svc_cnt * 100.0) if p_svc_cnt else 0.0
            avg_rts = (sum(p_rts) / len(p_rts)) if p_rts else 0.0
            portal_breakdown.append({
                "portal_id": p.get("portal_id", ""),
                "portal_name_en": p.get("portal_name_en", ""),
                "departments": len(p_depts),
                "sub_departments": p_sub_cnt,
                "services": p_svc_cnt,
                "doc_groups": p_doc_grp_cnt,
                "yt_services": p_yt_svc_cnt,
                "yt_coverage_pct": round(yt_pct, 1),
                "avg_rts_days": round(avg_rts, 1),
            })

        for sid, cnt in seen_service_ids.items():
            if cnt > 1:
                audit_issues.insert(0, {
                    "severity": "Critical",
                    "service_id": sid,
                    "service_name": sid,
                    "portal": "Multiple",
                    "issue": f"Duplicate service_id detected ({cnt} occurrences)",
                })

        return {
            "kpis": {
                "portals": len(portals),
                "departments": total_depts,
                "sub_departments": total_subdepts,
                "services": total_services,
                "doc_groups": total_doc_groups,
                "docs_listed": total_docs_listed,
                "yt_videos": total_yt_videos,
                "services_with_yt": services_with_yt,
                "yt_coverage_pct": round((services_with_yt / total_services * 100.0) if total_services else 0.0, 1),
                "free_services": free_services,
                "paid_services": paid_services,
                "avg_fee_inr": round((sum(fees) / len(fees)) if fees else 0.0, 2),
                "avg_rts_days": round((sum(rts_days_list) / len(rts_days_list)) if rts_days_list else 0.0, 1),
            },
            "rule_counts": dict(rule_counts),
            "portal_breakdown": portal_breakdown,
            "audit_issues": audit_issues,
        }

    @staticmethod
    def extract_selective_tree(
        data: Dict[str, Any],
        selected_service_ids: Set[str],
        selected_portal_ids: Optional[Set[str]] = None,
        selected_dept_ids: Optional[Set[str]] = None,
        selected_subdept_ids: Optional[Set[str]] = None,
    ) -> Dict[str, Any]:
        selected_portal_ids = selected_portal_ids or set()
        selected_dept_ids = selected_dept_ids or set()
        selected_subdept_ids = selected_subdept_ids or set()

        out = {k: copy.deepcopy(v) for k, v in data.items() if k != "portals"}
        out["last_updated"] = datetime.now().strftime("%Y-%m-%d")
        out["export_metadata"] = {
            "export_type": "selective_subtree",
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "selected_service_count": len(selected_service_ids),
        }

        new_portals = []
        for p in data.get("portals", []):
            pid = p.get("portal_id", "")
            new_depts = []
            for d in p.get("departments", []):
                did = d.get("department_id", "")
                new_subs = []
                for sd in d.get("sub_departments", []):
                    sdid = sd.get("sub_department_id", "")
                    kept_svcs = [
                        copy.deepcopy(s)
                        for s in sd.get("services", [])
                        if s.get("service_id") in selected_service_ids
                    ]
                    if kept_svcs or (sdid in selected_subdept_ids and not sd.get("services")):
                        sd_copy = {k: copy.deepcopy(v) for k, v in sd.items() if k != "services"}
                        sd_copy["services"] = kept_svcs
                        new_subs.append(sd_copy)

                if new_subs or (did in selected_dept_ids and not d.get("sub_departments")):
                    d_copy = {k: copy.deepcopy(v) for k, v in d.items() if k != "sub_departments"}
                    d_copy["sub_departments"] = new_subs
                    new_depts.append(d_copy)

            if new_depts or (pid in selected_portal_ids and not p.get("departments")):
                p_copy = {k: copy.deepcopy(v) for k, v in p.items() if k != "departments"}
                p_copy["departments"] = new_depts
                new_portals.append(p_copy)

        out["portals"] = new_portals
        return out

    @staticmethod
    def merge_selective_data(
        target_data: Dict[str, Any],
        incoming_data: Dict[str, Any],
        conflict_mode: str = "skip",
    ) -> Dict[str, int]:
        stats = {
            "portals_added": 0,
            "depts_added": 0,
            "subdepts_added": 0,
            "services_added": 0,
            "services_overwritten": 0,
            "services_skipped": 0,
            "services_renamed": 0,
        }
        all_existing_svc_ids = TreeDataEngine.collect_all_ids(target_data)["service"]

        target_portals = target_data.setdefault("portals", [])
        portal_index = {p.get("portal_id"): p for p in target_portals}

        for inc_p in incoming_data.get("portals", []):
            pid = inc_p.get("portal_id")
            if pid not in portal_index:
                new_p = copy.deepcopy(inc_p)
                target_portals.append(new_p)
                portal_index[pid] = new_p
                stats["portals_added"] += 1
                for d in new_p.get("departments", []):
                    stats["depts_added"] += 1
                    for sd in d.get("sub_departments", []):
                        stats["subdepts_added"] += 1
                        for s in sd.get("services", []):
                            sid = s.get("service_id", "")
                            if sid in all_existing_svc_ids and conflict_mode == "rename":
                                s["service_id"] = TreeDataEngine.slugify_id("", sid, all_existing_svc_ids)
                                stats["services_renamed"] += 1
                            all_existing_svc_ids.add(s.get("service_id", ""))
                            stats["services_added"] += 1
                continue

            tgt_p = portal_index[pid]
            tgt_depts = tgt_p.setdefault("departments", [])
            dept_index = {d.get("department_id"): d for d in tgt_depts}

            for inc_d in inc_p.get("departments", []):
                did = inc_d.get("department_id")
                if did not in dept_index:
                    new_d = copy.deepcopy(inc_d)
                    tgt_depts.append(new_d)
                    dept_index[did] = new_d
                    stats["depts_added"] += 1
                    for sd in new_d.get("sub_departments", []):
                        stats["subdepts_added"] += 1
                        for s in sd.get("services", []):
                            sid = s.get("service_id", "")
                            if sid in all_existing_svc_ids and conflict_mode == "rename":
                                s["service_id"] = TreeDataEngine.slugify_id("", sid, all_existing_svc_ids)
                                stats["services_renamed"] += 1
                            all_existing_svc_ids.add(s.get("service_id", ""))
                            stats["services_added"] += 1
                    continue

                tgt_d = dept_index[did]
                tgt_subs = tgt_d.setdefault("sub_departments", [])
                sub_index = {sd.get("sub_department_id"): sd for sd in tgt_subs}

                for inc_sd in inc_d.get("sub_departments", []):
                    sdid = inc_sd.get("sub_department_id")
                    if sdid not in sub_index:
                        new_sd = copy.deepcopy(inc_sd)
                        tgt_subs.append(new_sd)
                        sub_index[sdid] = new_sd
                        stats["subdepts_added"] += 1
                        for s in new_sd.get("services", []):
                            sid = s.get("service_id", "")
                            if sid in all_existing_svc_ids and conflict_mode == "rename":
                                s["service_id"] = TreeDataEngine.slugify_id("", sid, all_existing_svc_ids)
                                stats["services_renamed"] += 1
                            all_existing_svc_ids.add(s.get("service_id", ""))
                            stats["services_added"] += 1
                        continue

                    tgt_sd = sub_index[sdid]
                    tgt_svcs = tgt_sd.setdefault("services", [])
                    svc_idx_map = {s.get("service_id"): i for i, s in enumerate(tgt_svcs)}

                    for inc_s in inc_sd.get("services", []):
                        sid = inc_s.get("service_id")
                        if sid in svc_idx_map:
                            if conflict_mode == "skip":
                                stats["services_skipped"] += 1
                            elif conflict_mode == "overwrite":
                                tgt_svcs[svc_idx_map[sid]] = copy.deepcopy(inc_s)
                                stats["services_overwritten"] += 1
                            elif conflict_mode == "rename":
                                cloned = copy.deepcopy(inc_s)
                                new_id = TreeDataEngine.slugify_id("", sid, all_existing_svc_ids)
                                cloned["service_id"] = new_id
                                all_existing_svc_ids.add(new_id)
                                tgt_svcs.append(cloned)
                                svc_idx_map[new_id] = len(tgt_svcs) - 1
                                stats["services_renamed"] += 1
                                stats["services_added"] += 1
                        else:
                            cloned = copy.deepcopy(inc_s)
                            if sid in all_existing_svc_ids and conflict_mode == "rename":
                                new_id = TreeDataEngine.slugify_id("", sid, all_existing_svc_ids)
                                cloned["service_id"] = new_id
                                stats["services_renamed"] += 1
                            all_existing_svc_ids.add(cloned.get("service_id", ""))
                            tgt_svcs.append(cloned)
                            svc_idx_map[cloned.get("service_id", "")] = len(tgt_svcs) - 1
                            stats["services_added"] += 1

        return stats

    @staticmethod
    def export_to_csv(
        data: Dict[str, Any],
        filepath: str,
        only_service_ids: Optional[Set[str]] = None,
    ) -> int:
        headers = [
            "Portal ID", "Portal (EN)", "Portal (MR)", "Portal URL",
            "Department (EN)", "Sub-Department (EN)",
            "Service ID", "Service Name (EN)", "Service Name (MR)",
            "Direct URL", "RTS Time Limit (Days)", "Govt Fee (INR)",
            "Designated Officer", "Validity", "Prerequisites",
            "Document Groups Summary", "Steps Count",
            "YouTube Count", "Top YouTube Channel", "Top YouTube URL", "Top YouTube Views",
        ]
        count = 0
        with open(filepath, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for p, d, sd, s in TreeDataEngine.collect_all_services_flat(data):
                sid = s.get("service_id", "")
                if only_service_ids is not None and sid not in only_service_ids:
                    continue
                doc_summary = " | ".join(
                    f"{dg.get('group_name_en', '')} [{dg.get('rule_display', dg.get('rule', ''))}]: "
                    + "; ".join(dg.get("documents", []))
                    for dg in s.get("doc_list", [])
                )
                vids = s.get("reference_links", {}).get("youtube", []) if isinstance(s.get("reference_links"), dict) else []
                top_v = max(vids, key=lambda x: int(x.get("views_verified", 0) or 0)) if vids else {}
                writer.writerow([
                    p.get("portal_id", ""),
                    p.get("portal_name_en", ""),
                    p.get("portal_name_mr", ""),
                    p.get("official_url", ""),
                    d.get("department_name_en", ""),
                    sd.get("sub_department_name_en", ""),
                    sid,
                    s.get("service_name_en", ""),
                    s.get("service_name_mr", ""),
                    s.get("official_direct_url", p.get("official_url", "")),
                    s.get("rts_time_limit_days", ""),
                    s.get("govt_fee_inr", ""),
                    s.get("designated_officer", ""),
                    s.get("validity", ""),
                    ", ".join(s.get("prerequisite_services", [])),
                    doc_summary,
                    len(s.get("navigation_tree_steps", [])),
                    len(vids),
                    top_v.get("channel", ""),
                    top_v.get("url", ""),
                    top_v.get("views_verified", ""),
                ])
                count += 1
        return count

    @staticmethod
    def _badge_color(rule: str) -> Tuple[str, str]:
        mapping = {
            "MANDATORY_ALL": ("#B91C1C", "#FEE2E2"),
            "ANY_ONE_OF": ("#B45309", "#FEF3C7"),
            "ANY_TWO_OF": ("#6D28D9", "#EDE9FE"),
            "CONDITIONAL": ("#1D4ED8", "#DBEAFE"),
        }
        return mapping.get(rule, ("#374151", "#F3F4F6"))

    @staticmethod
    def render_service_html(
        service: Dict[str, Any],
        portal: Optional[Dict[str, Any]] = None,
        dept: Optional[Dict[str, Any]] = None,
        subdept: Optional[Dict[str, Any]] = None,
    ) -> str:
        e = html.escape
        breadcrumb_parts = []
        if portal:
            breadcrumb_parts.append(e(portal.get("portal_name_en", "")))
        if dept:
            breadcrumb_parts.append(e(dept.get("department_name_en", "")))
        if subdept:
            breadcrumb_parts.append(e(subdept.get("sub_department_name_en", "")))
        breadcrumb = " &rsaquo; ".join(breadcrumb_parts)

        direct_url = service.get("official_direct_url") or (portal.get("official_url", "") if portal else "")
        fee = service.get("govt_fee_inr", 0)
        fee_txt = "FREE (₹0)" if float(fee or 0) == 0 else f"₹{float(fee):.2f}"
        rts = service.get("rts_time_limit_days", "—")
        officer = service.get("designated_officer") or "—"
        validity = service.get("validity") or "—"

        doc_html = ""
        for dg in service.get("doc_list", []):
            rule = dg.get("rule", "MANDATORY_ALL")
            fg, bg = TreeDataEngine._badge_color(rule)
            items_li = "".join(f"<li>{e(doc)}</li>" for doc in dg.get("documents", []))
            notes_html = f"<div style='color:#4B5563;font-size:12px;margin-top:4px;'><b>Note:</b> {e(dg['notes'])}</div>" if dg.get("notes") else ""
            doc_html += f"""
            <div style="border:1px solid #E2E8F0;border-radius:8px;padding:10px 12px;margin-bottom:10px;background:#FFFFFF;">
                <div style="margin-bottom:6px;">
                    <span style="font-weight:700;color:#0F172A;font-size:14px;">{e(dg.get('group_name_en', ''))}</span>
                    {f"<span style='color:#475569;font-size:13px;'> ({e(dg.get('group_name_mr', ''))})</span>" if dg.get('group_name_mr') else ""}
                    &nbsp;
                    <span style="background:{bg};color:{fg};padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700;">
                        {e(dg.get('rule_display', rule))}
                    </span>
                </div>
                <ul style="margin:4px 0 0 18px;padding:0;color:#1E293B;font-size:13px;">{items_li}</ul>
                {notes_html}
            </div>
            """
        if not doc_html:
            doc_html = "<p style='color:#64748B;'>No document groups listed.</p>"

        steps_li = "".join(
            f"<div style='margin-bottom:4px;font-size:13px;color:#1E293B;'>{e(st)}</div>"
            for st in service.get("navigation_tree_steps", [])
        ) or "<p style='color:#64748B;'>No steps listed.</p>"

        vids = service.get("reference_links", {}).get("youtube", []) if isinstance(service.get("reference_links"), dict) else []
        yt_html = ""
        for v in vids:
            vurl = e(v.get("url", ""))
            views = int(v.get("views_verified", 0) or 0)
            yt_html += f"""
            <div style="padding:6px 10px;border-left:3px solid #DC2626;background:#FEF2F2;margin-bottom:6px;border-radius:4px;">
                <a href="{vurl}" style="color:#991B1B;font-weight:700;text-decoration:none;">&#9654; {e(v.get('title', vurl))}</a><br/>
                <span style="font-size:12px;color:#475569;">Channel: <b>{e(v.get('channel', ''))}</b> &bull; Views: <b>{views:,}</b> &bull; Published: {e(v.get('publish_date', ''))} &bull; {e(v.get('language', 'Marathi'))}</span>
            </div>
            """
        if not yt_html:
            yt_html = "<p style='color:#64748B;'>No verified high-view YouTube tutorial linked.</p>"

        extra_blocks = ""
        if service.get("prerequisite_services"):
            prereqs = ", ".join(f"<code>{e(x)}</code>" for x in service["prerequisite_services"])
            extra_blocks += f"<p style='font-size:13px;'><b>Prerequisites:</b> {prereqs}</p>"
        if service.get("common_rejection_reasons"):
            rej_li = "".join(f"<li>{e(r)}</li>" for r in service["common_rejection_reasons"])
            extra_blocks += f"<h3 style='color:#991B1B;margin-top:12px;'>Common Rejection Reasons</h3><ul style='font-size:13px;'>{rej_li}</ul>"
        if service.get("pro_tips"):
            tip_li = "".join(f"<li>{e(t)}</li>" for t in service["pro_tips"])
            extra_blocks += f"<h3 style='color:#047857;margin-top:12px;'>Operator Pro Tips</h3><ul style='font-size:13px;'>{tip_li}</ul>"

        url_block = (
            f"<div style='margin-top:6px;font-size:13px;'><b>Official Portal:</b> "
            f"<a href='{e(direct_url)}' style='color:#2563EB;'>{e(direct_url)}</a></div>"
            if direct_url else ""
        )

        return f"""
        <div style="font-family:'Nirmala UI','Segoe UI',sans-serif;color:#0F172A;line-height:1.45;">
            <div style="font-size:11px;color:#64748B;margin-bottom:4px;">{breadcrumb}</div>
            <h2 style="margin:0 0 2px 0;color:#1E3A8A;">{e(service.get('service_name_en', ''))}</h2>
            <div style="font-size:15px;color:#334155;font-weight:600;margin-bottom:10px;">{e(service.get('service_name_mr', ''))}</div>
            <table style="width:100%;border-collapse:collapse;margin-bottom:10px;background:#F8FAFC;border:1px solid #E2E8F0;">
                <tr>
                    <td style="padding:6px 10px;border:1px solid #E2E8F0;"><b>Service ID:</b> <code>{e(service.get('service_id', ''))}</code></td>
                    <td style="padding:6px 10px;border:1px solid #E2E8F0;"><b>Govt Fee:</b> {e(fee_txt)}</td>
                    <td style="padding:6px 10px;border:1px solid #E2E8F0;"><b>RTS Limit:</b> {e(str(rts))} days</td>
                </tr>
                <tr>
                    <td style="padding:6px 10px;border:1px solid #E2E8F0;" colspan="2"><b>Designated Officer:</b> {e(officer)}</td>
                    <td style="padding:6px 10px;border:1px solid #E2E8F0;"><b>Validity:</b> {e(validity)}</td>
                </tr>
            </table>
            {url_block}
            <h3 style="color:#0F172A;border-bottom:2px solid #E2E8F0;padding-bottom:4px;margin-top:14px;">Required Documents (आवश्यक कागदपत्रे)</h3>
            {doc_html}
            <h3 style="color:#0F172A;border-bottom:2px solid #E2E8F0;padding-bottom:4px;margin-top:14px;">Step-by-Step Navigation</h3>
            {steps_li}
            <h3 style="color:#0F172A;border-bottom:2px solid #E2E8F0;padding-bottom:4px;margin-top:14px;">Verified YouTube Tutorials</h3>
            {yt_html}
            {extra_blocks}
        </div>
        """

    @staticmethod
    def export_to_html_checklist(
        data: Dict[str, Any],
        filepath: str,
        only_service_ids: Optional[Set[str]] = None,
        doc_title: str = "Maharashtra Government Services Checklist",
    ) -> int:
        cards = []
        for p, d, sd, s in TreeDataEngine.collect_all_services_flat(data):
            if only_service_ids is not None and s.get("service_id") not in only_service_ids:
                continue
            card_inner = TreeDataEngine.render_service_html(s, p, d, sd)
            cards.append(
                f"<section style='border:1px solid #CBD5E1;border-radius:10px;padding:16px 20px;"
                f"margin-bottom:22px;page-break-inside:avoid;background:#FFFFFF;'>{card_inner}</section>"
            )

        full_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>{html.escape(doc_title)}</title>
<style>
  body {{ font-family: 'Nirmala UI', 'Segoe UI', Arial, sans-serif; background:#F1F5F9; margin:0; padding:24px; color:#0F172A; }}
  .container {{ max-width: 960px; margin: 0 auto; }}
  header {{ background:#1E3A8A; color:#FFFFFF; padding:18px 24px; border-radius:10px; margin-bottom:20px; }}
  @media print {{ body {{ background:#FFFFFF; padding:0; }} header {{ background:#1E3A8A !important; -webkit-print-color-adjust:exact; }} }}
</style>
</head>
<body>
<div class="container">
  <header>
    <h1 style="margin:0;font-size:22px;">{html.escape(doc_title)}</h1>
    <div style="font-size:13px;opacity:0.9;margin-top:4px;">Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')} &bull; Services Included: {len(cards)}</div>
  </header>
  {''.join(cards)}
</div>
</body>
</html>"""
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(full_html)
        return len(cards)


# =============================================================================
# 2. PYSIDE6 GUI COMPONENTS
# =============================================================================
if PYSIDE6_AVAILABLE:

    def make_mono_font(size: int = 10) -> QFont:
        f = QFont()
        f.setFamilies(["Consolas", "Nirmala UI", "Segoe UI"])
        f.setPointSize(size)
        return f

    def configure_interactive_header(
        header: QHeaderView,
        initial_widths: List[int],
        stretch_last: bool = False,
        min_width: int = 45,
    ) -> None:
        """
        Ensures EVERY column divider line can be selected and dragged freely by the user,
        with clean horizontal scrolling when content exceeds viewport width.
        """
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(stretch_last)
        header.setMinimumSectionSize(min_width)
        header.setSectionsMovable(False)
        for col, w in enumerate(initial_widths):
            if col < header.count():
                header.resizeSection(col, w)

    def build_theme(theme: str = "light") -> Tuple[QPalette, str]:
        """Returns an explicit (QPalette, QSS) pair for crisp Light or Dark mode."""
        pal = QPalette()
        if theme == "dark":
            bg_win, bg_base, bg_alt = "#0F172A", "#1E293B", "#263348"
            fg_main, fg_muted, border = "#F1F5F9", "#94A3B8", "#334155"
            sel_bg, sel_fg = "#1D4ED8", "#FFFFFF"
            hdr_bg, hdr_fg = "#1E293B", "#E2E8F0"
            tab_bg, tab_fg, tab_sel_fg = "#1E293B", "#CBD5E1", "#60A5FA"
            btn_bg, btn_hover = "#1E293B", "#334155"
            group_title = "#93C5FD"
        else:
            bg_win, bg_base, bg_alt = "#F8FAFC", "#FFFFFF", "#F1F5F9"
            fg_main, fg_muted, border = "#0F172A", "#64748B", "#CBD5E1"
            sel_bg, sel_fg = "#DBEAFE", "#1E3A8A"
            hdr_bg, hdr_fg = "#E2E8F0", "#0F172A"
            tab_bg, tab_fg, tab_sel_fg = "#E2E8F0", "#334155", "#1D4ED8"
            btn_bg, btn_hover = "#FFFFFF", "#F1F5F9"
            group_title = "#1E3A8A"

        pal.setColor(QPalette.ColorRole.Window, QColor(bg_win))
        pal.setColor(QPalette.ColorRole.WindowText, QColor(fg_main))
        pal.setColor(QPalette.ColorRole.Base, QColor(bg_base))
        pal.setColor(QPalette.ColorRole.AlternateBase, QColor(bg_alt))
        pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1E293B"))
        pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#FFFFFF"))
        pal.setColor(QPalette.ColorRole.Text, QColor(fg_main))
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(fg_muted))
        pal.setColor(QPalette.ColorRole.Button, QColor(btn_bg))
        pal.setColor(QPalette.ColorRole.ButtonText, QColor(fg_main))
        pal.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
        pal.setColor(QPalette.ColorRole.Link, QColor("#3B82F6"))
        pal.setColor(QPalette.ColorRole.Highlight, QColor(sel_bg))
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor(sel_fg))

        qss = f"""
        QMainWindow, QDialog, QWidget {{
            background-color: {bg_win};
            color: {fg_main};
            font-family: "Nirmala UI", "Segoe UI", sans-serif;
            font-size: 13px;
        }}
        QLabel, QCheckBox, QRadioButton {{
            background-color: transparent;
            color: {fg_main};
        }}
        QMenuBar {{
            background-color: {bg_base};
            color: {fg_main};
            border-bottom: 1px solid {border};
        }}
        QMenuBar::item {{
            background: transparent;
            color: {fg_main};
            padding: 5px 10px;
        }}
        QMenuBar::item:selected {{
            background: {sel_bg};
            color: {sel_fg};
        }}
        QMenu {{
            background-color: {bg_base};
            color: {fg_main};
            border: 1px solid {border};
            padding: 4px;
        }}
        QMenu::item {{
            padding: 6px 20px;
            color: {fg_main};
        }}
        QMenu::item:selected {{
            background-color: {sel_bg};
            color: {sel_fg};
        }}
        QToolBar {{
            background-color: {bg_base};
            border-bottom: 1px solid {border};
            spacing: 5px;
            padding: 4px 8px;
        }}
        QToolBar QToolButton {{
            background-color: transparent;
            padding: 5px 9px;
            border-radius: 6px;
            color: {fg_main};
            font-weight: 600;
        }}
        QToolBar QToolButton:hover {{
            background-color: {sel_bg};
            color: {sel_fg};
        }}
        QStatusBar {{
            background-color: {bg_base};
            color: {fg_muted};
            border-top: 1px solid {border};
        }}
        QTreeWidget, QTableWidget, QListWidget, QTextBrowser, QPlainTextEdit, QTextEdit {{
            background-color: {bg_base};
            alternate-background-color: {bg_alt};
            color: {fg_main};
            border: 1px solid {border};
            border-radius: 6px;
            selection-background-color: {sel_bg};
            selection-color: {sel_fg};
        }}
        QTreeWidget::item, QListWidget::item {{
            padding: 4px 3px;
            color: {fg_main};
        }}
        QTreeWidget::item:selected, QListWidget::item:selected, QTableWidget::item:selected {{
            background-color: {sel_bg};
            color: {sel_fg};
        }}
        QTreeWidget::indicator, QListWidget::indicator {{
            width: 15px;
            height: 15px;
            border: 1.5px solid #64748B;
            border-radius: 3px;
            background-color: {bg_base};
        }}
        QTreeWidget::indicator:checked, QListWidget::indicator:checked {{
            background-color: #2563EB;
            border-color: #1D4ED8;
        }}
        QTreeWidget::indicator:indeterminate {{
            background-color: #93C5FD;
            border-color: #2563EB;
        }}
        QHeaderView::section {{
            background-color: {hdr_bg};
            color: {hdr_fg};
            font-weight: 700;
            padding: 5px 8px;
            border: none;
            border-right: 1px solid {border};
            border-bottom: 1px solid {border};
        }}
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
            background-color: {bg_base};
            color: {fg_main};
            border: 1px solid {border};
            border-radius: 6px;
            padding: 4px 8px;
            min-height: 22px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {bg_base};
            color: {fg_main};
            selection-background-color: {sel_bg};
            selection-color: {sel_fg};
            border: 1px solid {border};
        }}
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTextEdit:focus, QPlainTextEdit:focus {{
            border: 1.5px solid #2563EB;
        }}
        QPushButton {{
            background-color: {btn_bg};
            border: 1px solid {border};
            border-radius: 6px;
            padding: 5px 11px;
            font-weight: 600;
            color: {fg_main};
        }}
        QPushButton:hover {{
            background-color: {btn_hover};
            border-color: #94A3B8;
        }}
        QPushButton:checked {{
            background-color: #2563EB;
            border-color: #1D4ED8;
            color: #FFFFFF;
        }}
        QPushButton[class="primary"] {{
            background-color: #2563EB;
            border-color: #1D4ED8;
            color: #FFFFFF;
        }}
        QPushButton[class="primary"]:hover {{
            background-color: #1D4ED8;
        }}
        QPushButton[class="success"] {{
            background-color: #059669;
            border-color: #047857;
            color: #FFFFFF;
        }}
        QPushButton[class="success"]:hover {{
            background-color: #047857;
        }}
        QPushButton[class="danger"] {{
            background-color: #FEF2F2;
            border-color: #FCA5A5;
            color: #B91C1C;
        }}
        QPushButton[class="danger"]:hover {{
            background-color: #FEE2E2;
        }}
        QGroupBox {{
            font-weight: 700;
            color: {group_title};
            border: 1px solid {border};
            border-radius: 8px;
            margin-top: 10px;
            padding-top: 10px;
            background-color: {bg_base};
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 6px;
        }}
        QTabWidget::pane {{
            border: 1px solid {border};
            border-radius: 6px;
            background: {bg_base};
        }}
        QTabBar::tab {{
            background: {tab_bg};
            color: {tab_fg};
            padding: 7px 14px;
            margin-right: 3px;
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
            font-weight: 600;
        }}
        QTabBar::tab:selected {{
            background: {bg_base};
            color: {tab_sel_fg};
            border: 1px solid {border};
            border-bottom: none;
        }}
        QScrollArea {{
            background-color: {bg_base};
            border: none;
        }}
        QFrame[class="kpi_card"] {{
            background: {bg_base};
            border: 1px solid {border};
            border-radius: 8px;
            padding: 10px;
        }}
        """
        return pal, qss

    class SimpleListEditorWidget(QWidget):
        """Reusable CRUD list editor with Add, Edit, Delete, Move Up/Down & optional Auto-Number."""

        def __init__(self, title: str = "", allow_renumber: bool = False, on_change=None, parent: Optional[QWidget] = None):
            super().__init__(parent)
            self._on_change = on_change
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            if title:
                lbl = QLabel(title)
                lbl.setStyleSheet("font-weight:700;")
                layout.addWidget(lbl)

            self.list_widget = QListWidget()
            self.list_widget.setAlternatingRowColors(True)
            self.list_widget.setWordWrap(True)
            self.list_widget.itemDoubleClicked.connect(self.edit_selected)
            layout.addWidget(self.list_widget)

            btn_row = QHBoxLayout()
            btn_add = QPushButton("+ Add")
            btn_edit = QPushButton("Edit")
            btn_del = QPushButton("Remove")
            btn_del.setProperty("class", "danger")
            btn_up = QPushButton("↑")
            btn_down = QPushButton("↓")
            btn_up.setFixedWidth(34)
            btn_down.setFixedWidth(34)

            btn_add.clicked.connect(self.add_item)
            btn_edit.clicked.connect(self.edit_selected)
            btn_del.clicked.connect(self.remove_selected)
            btn_up.clicked.connect(lambda: self.move_selected(-1))
            btn_down.clicked.connect(lambda: self.move_selected(1))

            for b in (btn_add, btn_edit, btn_del, btn_up, btn_down):
                btn_row.addWidget(b)

            if allow_renumber:
                btn_renum = QPushButton("1..N Renumber")
                btn_renum.clicked.connect(self.renumber_items)
                btn_row.addWidget(btn_renum)

            btn_row.addStretch()
            layout.addLayout(btn_row)

        def _notify(self) -> None:
            if callable(self._on_change):
                self._on_change()

        def set_items(self, items: List[str]) -> None:
            self.list_widget.clear()
            for it in items:
                self.list_widget.addItem(str(it))

        def get_items(self) -> List[str]:
            return [
                self.list_widget.item(i).text().strip()
                for i in range(self.list_widget.count())
                if self.list_widget.item(i).text().strip()
            ]

        def add_item(self) -> None:
            text, ok = QInputDialog.getMultiLineText(self, "Add Entry", "Enter text:")
            if ok and text.strip():
                self.list_widget.addItem(text.strip())
                self._notify()

        def edit_selected(self) -> None:
            item = self.list_widget.currentItem()
            if not item:
                return
            text, ok = QInputDialog.getMultiLineText(self, "Edit Entry", "Update text:", item.text())
            if ok and text.strip():
                item.setText(text.strip())
                self._notify()

        def remove_selected(self) -> None:
            row = self.list_widget.currentRow()
            if row >= 0:
                self.list_widget.takeItem(row)
                self._notify()

        def move_selected(self, delta: int) -> None:
            row = self.list_widget.currentRow()
            target = row + delta
            if row < 0 or target < 0 or target >= self.list_widget.count():
                return
            item = self.list_widget.takeItem(row)
            self.list_widget.insertItem(target, item)
            self.list_widget.setCurrentRow(target)
            self._notify()

        def renumber_items(self) -> None:
            for i in range(self.list_widget.count()):
                txt = re.sub(r"^\d+\.\s*", "", self.list_widget.item(i).text().strip())
                self.list_widget.item(i).setText(f"{i + 1}. {txt}")
            self._notify()

    class DocGroupDialog(QDialog):
        """Structured editor for a Document Rule Group."""

        def __init__(self, doc_group: Optional[Dict[str, Any]] = None, parent: Optional[QWidget] = None):
            super().__init__(parent)
            self.setWindowTitle("Document Rule Group Editor")
            self.resize(640, 540)

            layout = QVBoxLayout(self)
            form = QFormLayout()

            self.en_edit = QLineEdit()
            self.mr_edit = QLineEdit()
            self.rule_combo = QComboBox()
            self.rule_combo.addItems(VALID_DOC_RULES)
            self.min_req_spin = QSpinBox()
            self.min_req_spin.setRange(1, 50)
            self.cond_edit = QLineEdit()
            self.cond_edit.setPlaceholderText("e.g., If applicant is under 18 / married woman / SC-ST")
            self.notes_edit = QLineEdit()
            self.notes_edit.setPlaceholderText("Optional notes (e.g., deemed dates, compression limit)")

            form.addRow("Group Name (English)*:", self.en_edit)
            form.addRow("Group Name (Marathi):", self.mr_edit)
            form.addRow("Selection Rule:", self.rule_combo)
            form.addRow("Min Required (for Conditional):", self.min_req_spin)
            form.addRow("Condition (if Conditional):", self.cond_edit)
            form.addRow("Notes:", self.notes_edit)
            layout.addLayout(form)

            self.docs_editor = SimpleListEditorWidget("Documents in this Group (Double-click to edit):")
            layout.addWidget(self.docs_editor)

            self.rule_combo.currentTextChanged.connect(self._toggle_conditional_fields)

            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(self._validate_and_accept)
            buttons.rejected.connect(self.reject)
            layout.addWidget(buttons)

            if doc_group:
                self.en_edit.setText(doc_group.get("group_name_en", ""))
                self.mr_edit.setText(doc_group.get("group_name_mr", ""))
                idx = self.rule_combo.findText(doc_group.get("rule", "MANDATORY_ALL"))
                if idx >= 0:
                    self.rule_combo.setCurrentIndex(idx)
                self.min_req_spin.setValue(int(doc_group.get("min_required", 1) or 1))
                self.cond_edit.setText(doc_group.get("condition", ""))
                self.notes_edit.setText(doc_group.get("notes", ""))
                self.docs_editor.set_items(doc_group.get("documents", []))
            self._toggle_conditional_fields(self.rule_combo.currentText())

        def _toggle_conditional_fields(self, rule: str) -> None:
            is_cond = rule == "CONDITIONAL"
            self.min_req_spin.setEnabled(is_cond)
            self.cond_edit.setEnabled(is_cond)

        def _validate_and_accept(self) -> None:
            if not self.en_edit.text().strip():
                QMessageBox.warning(self, "Validation", "Group Name (English) is required.")
                return
            if not self.docs_editor.get_items():
                QMessageBox.warning(self, "Validation", "Please add at least one document to this group.")
                return
            self.accept()

        def get_result(self) -> Dict[str, Any]:
            return TreeDataEngine.format_doc_group(
                name_en=self.en_edit.text(),
                name_mr=self.mr_edit.text(),
                rule=self.rule_combo.currentText(),
                documents=self.docs_editor.get_items(),
                min_required=self.min_req_spin.value(),
                condition=self.cond_edit.text(),
                notes=self.notes_edit.text(),
            )

    class YouTubeVideoDialog(QDialog):
        """Editor for a YouTube tutorial reference entry."""

        def __init__(self, video: Optional[Dict[str, Any]] = None, min_views: int = 50000, parent: Optional[QWidget] = None):
            super().__init__(parent)
            self.min_views = min_views
            self.setWindowTitle("YouTube Tutorial Link Editor")
            self.resize(560, 310)

            layout = QVBoxLayout(self)
            form = QFormLayout()

            self.title_edit = QLineEdit()
            self.channel_edit = QLineEdit()
            self.url_edit = QLineEdit()
            self.url_edit.setPlaceholderText("https://www.youtube.com/watch?v=...")
            self.views_spin = QSpinBox()
            self.views_spin.setRange(0, 500_000_000)
            self.views_spin.setSingleStep(5000)
            self.date_edit = QLineEdit()
            self.date_edit.setPlaceholderText("YYYY-MM-DD")
            self.lang_combo = QComboBox()
            self.lang_combo.setEditable(True)
            self.lang_combo.addItems(["Marathi", "Hindi", "English", "Marathi/Hindi"])

            self.warn_lbl = QLabel("")

            url_row = QHBoxLayout()
            url_row.addWidget(self.url_edit)
            btn_test = QPushButton("Open 🌐")
            btn_test.clicked.connect(lambda: webbrowser.open(self.url_edit.text().strip()) if self.url_edit.text().strip() else None)
            url_row.addWidget(btn_test)

            form.addRow("Video Title*:", self.title_edit)
            form.addRow("Channel Name*:", self.channel_edit)
            form.addRow("YouTube URL*:", url_row)
            form.addRow("Verified Views:", self.views_spin)
            form.addRow("Publish Date:", self.date_edit)
            form.addRow("Language:", self.lang_combo)
            layout.addLayout(form)
            layout.addWidget(self.warn_lbl)

            self.views_spin.valueChanged.connect(self._check_threshold)

            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(self._validate_and_accept)
            buttons.rejected.connect(self.reject)
            layout.addWidget(buttons)

            if video:
                self.title_edit.setText(video.get("title", ""))
                self.channel_edit.setText(video.get("channel", ""))
                self.url_edit.setText(video.get("url", ""))
                self.views_spin.setValue(int(video.get("views_verified", 0) or 0))
                self.date_edit.setText(video.get("publish_date", ""))
                self.lang_combo.setCurrentText(video.get("language", "Marathi"))
            else:
                self.date_edit.setText(datetime.now().strftime("%Y-%m-%d"))
            self._check_threshold(self.views_spin.value())

        def _check_threshold(self, val: int) -> None:
            if val < self.min_views:
                self.warn_lbl.setStyleSheet("color:#D97706;font-weight:600;")
                self.warn_lbl.setText(f"⚠ Note: Views ({val:,}) are below policy threshold ({self.min_views:,}).")
            else:
                self.warn_lbl.setStyleSheet("color:#059669;font-weight:600;")
                self.warn_lbl.setText(f"✓ Meets high-view curation policy (>= {self.min_views:,} views).")

        def _validate_and_accept(self) -> None:
            if not self.title_edit.text().strip() or not self.url_edit.text().strip():
                QMessageBox.warning(self, "Validation", "Video Title and YouTube URL are required.")
                return
            self.accept()

        def get_result(self) -> Dict[str, Any]:
            return {
                "platform": "YouTube",
                "title": self.title_edit.text().strip(),
                "channel": self.channel_edit.text().strip(),
                "url": self.url_edit.text().strip(),
                "views_verified": self.views_spin.value(),
                "publish_date": self.date_edit.text().strip(),
                "language": self.lang_combo.currentText().strip() or "Marathi",
            }

    class PrerequisitePickerDialog(QDialog):
        """Searchable checklist dialog to select prerequisite_services."""

        def __init__(self, all_services: List[Tuple[str, str]], selected_ids: List[str], current_id: str, parent=None):
            super().__init__(parent)
            self.setWindowTitle("Select Prerequisite Services")
            self.resize(560, 440)
            selected_set = set(selected_ids)

            layout = QVBoxLayout(self)
            self.search_edit = QLineEdit()
            self.search_edit.setPlaceholderText("Filter services by name or ID...")
            self.search_edit.textChanged.connect(self._filter)
            layout.addWidget(self.search_edit)

            self.list_widget = QListWidget()
            for sid, label in all_services:
                if sid == current_id:
                    continue
                item = QListWidgetItem(f"{label}  [{sid}]")
                item.setData(Qt.ItemDataRole.UserRole, sid)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if sid in selected_set else Qt.CheckState.Unchecked)
                self.list_widget.addItem(item)
            layout.addWidget(self.list_widget)

            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(self.accept)
            buttons.rejected.connect(self.reject)
            layout.addWidget(buttons)

        def _filter(self, txt: str) -> None:
            q = txt.strip().lower()
            for i in range(self.list_widget.count()):
                it = self.list_widget.item(i)
                it.setHidden(bool(q) and q not in it.text().lower())

        def get_selected_ids(self) -> List[str]:
            return [
                self.list_widget.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.list_widget.count())
                if self.list_widget.item(i).checkState() == Qt.CheckState.Checked
            ]

    class MoveNodeDialog(QDialog):
        """Allows moving/reparenting a Service, Sub-Department, or Department to a new parent container."""

        def __init__(self, kind: str, targets: List[Tuple[str, Dict[str, Any]]], parent=None):
            super().__init__(parent)
            self.setWindowTitle(f"Move {kind.replace('_', ' ').title()} to New Parent")
            self.resize(560, 360)
            self.targets = targets

            layout = QVBoxLayout(self)
            layout.addWidget(QLabel("Select destination parent:"))
            self.search = QLineEdit()
            self.search.setPlaceholderText("Filter destination...")
            self.search.textChanged.connect(self._filter)
            layout.addWidget(self.search)

            self.list_w = QListWidget()
            for idx, (label, _) in enumerate(targets):
                it = QListWidgetItem(label)
                it.setData(Qt.ItemDataRole.UserRole, idx)
                self.list_w.addItem(it)
            if self.list_w.count():
                self.list_w.setCurrentRow(0)
            layout.addWidget(self.list_w)

            btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            btns.accepted.connect(self.accept)
            btns.rejected.connect(self.reject)
            layout.addWidget(btns)

        def _filter(self, txt: str) -> None:
            q = txt.strip().lower()
            for i in range(self.list_w.count()):
                it = self.list_w.item(i)
                it.setHidden(bool(q) and q not in it.text().lower())

        def get_selected_target(self) -> Optional[Dict[str, Any]]:
            it = self.list_w.currentItem()
            if not it:
                return None
            return self.targets[it.data(Qt.ItemDataRole.UserRole)][1]

    class BulkEditDialog(QDialog):
        """Bulk-updates Fee, RTS Days, Officer, or Validity across all checked services."""

        def __init__(self, count: int, parent=None):
            super().__init__(parent)
            self.setWindowTitle(f"Bulk Edit {count} Checked Service(s)")
            self.resize(480, 260)

            layout = QVBoxLayout(self)
            layout.addWidget(QLabel(f"Tick ONLY the fields you want to overwrite across all {count} checked service(s):"))

            grid = QGridLayout()
            self.cb_fee = QCheckBox("Govt Fee (INR):")
            self.sp_fee = QDoubleSpinBox()
            self.sp_fee.setRange(0.0, 100000.0)
            self.sp_fee.setPrefix("₹ ")
            self.sp_fee.setEnabled(False)
            self.cb_fee.toggled.connect(self.sp_fee.setEnabled)

            self.cb_rts = QCheckBox("RTS Limit (Days):")
            self.sp_rts = QSpinBox()
            self.sp_rts.setRange(0, 365)
            self.sp_rts.setValue(15)
            self.sp_rts.setEnabled(False)
            self.cb_rts.toggled.connect(self.sp_rts.setEnabled)

            self.cb_officer = QCheckBox("Designated Officer:")
            self.ed_officer = QLineEdit()
            self.ed_officer.setEnabled(False)
            self.cb_officer.toggled.connect(self.ed_officer.setEnabled)

            self.cb_val = QCheckBox("Validity:")
            self.ed_val = QLineEdit()
            self.ed_val.setEnabled(False)
            self.cb_val.toggled.connect(self.ed_val.setEnabled)

            for r, (cb, w) in enumerate([
                (self.cb_fee, self.sp_fee),
                (self.cb_rts, self.sp_rts),
                (self.cb_officer, self.ed_officer),
                (self.cb_val, self.ed_val),
            ]):
                grid.addWidget(cb, r, 0)
                grid.addWidget(w, r, 1)

            layout.addLayout(grid)
            btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            btns.accepted.connect(self.accept)
            btns.rejected.connect(self.reject)
            layout.addWidget(btns)

        def get_updates(self) -> Dict[str, Any]:
            return {
                "govt_fee_inr": self.sp_fee.value() if self.cb_fee.isChecked() else None,
                "rts_time_limit_days": self.sp_rts.value() if self.cb_rts.isChecked() else None,
                "designated_officer": self.ed_officer.text() if self.cb_officer.isChecked() else None,
                "validity": self.ed_val.text() if self.cb_val.isChecked() else None,
            }

    class SelectiveImportDialog(QDialog):
        """Selective JSON Import/Merge dialog with interactive resizable columns."""

        def __init__(self, incoming_data: Dict[str, Any], filepath: str, parent=None):
            super().__init__(parent)
            self.incoming_data = incoming_data
            self.setWindowTitle(f"Selective Import / Merge — {Path(filepath).name}")
            self.resize(820, 600)

            layout = QVBoxLayout(self)
            info = QLabel(
                "Check the exact Portals, Departments, Sub-Departments, or Services to import "
                "into the active tree, then pick how to handle duplicate Service IDs:"
            )
            info.setWordWrap(True)
            layout.addWidget(info)

            top_bar = QHBoxLayout()
            btn_exp = QPushButton("Expand All")
            btn_col = QPushButton("Collapse All")
            btn_fit = QPushButton("↔ Auto-Fit")
            btn_chk = QPushButton("Check All")
            btn_uchk = QPushButton("Uncheck All")
            for b in (btn_exp, btn_col, btn_fit, btn_chk, btn_uchk):
                top_bar.addWidget(b)
            top_bar.addStretch()
            layout.addLayout(top_bar)

            self.tree = QTreeWidget()
            self.tree.setHeaderLabels(["Node (EN / MR)", "Type", "ID"])
            self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.tree.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            configure_interactive_header(self.tree.header(), [460, 95, 220], stretch_last=False)
            layout.addWidget(self.tree)

            btn_exp.clicked.connect(self.tree.expandAll)
            btn_col.clicked.connect(self.tree.collapseAll)
            btn_fit.clicked.connect(lambda: [self.tree.resizeColumnToContents(c) for c in range(3)])
            btn_chk.clicked.connect(lambda: self._set_all_checks(Qt.CheckState.Checked))
            btn_uchk.clicked.connect(lambda: self._set_all_checks(Qt.CheckState.Unchecked))

            conflict_box = QGroupBox("Conflict Resolution (when an imported Service ID already exists)")
            c_layout = QHBoxLayout(conflict_box)
            self.rb_skip = QRadioButton("Skip Existing (Safe)")
            self.rb_overwrite = QRadioButton("Overwrite Existing")
            self.rb_rename = QRadioButton("Keep Both (Auto-Rename ID)")
            self.rb_skip.setChecked(True)
            c_layout.addWidget(self.rb_skip)
            c_layout.addWidget(self.rb_overwrite)
            c_layout.addWidget(self.rb_rename)
            layout.addWidget(conflict_box)

            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Import Selected Nodes")
            buttons.accepted.connect(self.accept)
            buttons.rejected.connect(self.reject)
            layout.addWidget(buttons)

            self._populate_tree()
            self.tree.expandAll()

        def _populate_tree(self) -> None:
            self.tree.clear()
            for p in self.incoming_data.get("portals", []):
                p_item = QTreeWidgetItem(self.tree, [p.get("portal_name_en", ""), "Portal", p.get("portal_id", "")])
                p_item.setFlags(p_item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
                p_item.setCheckState(0, Qt.CheckState.Checked)
                p_item.setData(0, Qt.ItemDataRole.UserRole, ("portal", p.get("portal_id", "")))

                for d in p.get("departments", []):
                    d_item = QTreeWidgetItem(p_item, [d.get("department_name_en", ""), "Dept", d.get("department_id", "")])
                    d_item.setFlags(d_item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
                    d_item.setCheckState(0, Qt.CheckState.Checked)
                    d_item.setData(0, Qt.ItemDataRole.UserRole, ("department", d.get("department_id", "")))

                    for sd in d.get("sub_departments", []):
                        sd_item = QTreeWidgetItem(d_item, [sd.get("sub_department_name_en", ""), "Sub-Dept", sd.get("sub_department_id", "")])
                        sd_item.setFlags(sd_item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
                        sd_item.setCheckState(0, Qt.CheckState.Checked)
                        sd_item.setData(0, Qt.ItemDataRole.UserRole, ("sub_department", sd.get("sub_department_id", "")))

                        for s in sd.get("services", []):
                            s_item = QTreeWidgetItem(sd_item, [s.get("service_name_en", ""), "Service", s.get("service_id", "")])
                            s_item.setFlags(s_item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                            s_item.setCheckState(0, Qt.CheckState.Checked)
                            s_item.setData(0, Qt.ItemDataRole.UserRole, ("service", s.get("service_id", "")))

        def _set_all_checks(self, state: Qt.CheckState) -> None:
            for i in range(self.tree.topLevelItemCount()):
                self.tree.topLevelItem(i).setCheckState(0, state)

        def get_conflict_mode(self) -> str:
            if self.rb_overwrite.isChecked():
                return "overwrite"
            if self.rb_rename.isChecked():
                return "rename"
            return "skip"

        def get_selected_subtree(self) -> Dict[str, Any]:
            svc_ids, p_ids, d_ids, sd_ids = set(), set(), set(), set()

            def walk(item: QTreeWidgetItem):
                kind, nid = item.data(0, Qt.ItemDataRole.UserRole)
                if item.checkState(0) == Qt.CheckState.Checked:
                    if kind == "service":
                        svc_ids.add(nid)
                    elif kind == "portal":
                        p_ids.add(nid)
                    elif kind == "department":
                        d_ids.add(nid)
                    elif kind == "sub_department":
                        sd_ids.add(nid)
                for i in range(item.childCount()):
                    walk(item.child(i))

            for i in range(self.tree.topLevelItemCount()):
                walk(self.tree.topLevelItem(i))
            return TreeDataEngine.extract_selective_tree(self.incoming_data, svc_ids, p_ids, d_ids, sd_ids)

    class MainWindow(QMainWindow):
        """Main Desktop Studio Window (v2.0)."""

        def __init__(self):
            super().__init__()
            self.settings = QSettings(APP_ORG, APP_NAME)
            self.current_theme = str(self.settings.value("theme", "light"))
            self.setWindowTitle("Maharashtra Gov Services Tree Studio v2.0")
            self.resize(1480, 900)

            self.data: Dict[str, Any] = TreeDataEngine.create_empty_document()
            self.current_filepath: Optional[str] = None
            self.is_dirty: bool = False
            self._editor_dirty: bool = False
            self._loading_editor: bool = False

            self.undo_stack: List[Dict[str, Any]] = []
            self.redo_stack: List[Dict[str, Any]] = []
            self.max_history = 40

            self.current_node_ctx: Optional[Tuple[str, Dict[str, Any], Dict[str, Any]]] = None
            self._editing_doc_groups: List[Dict[str, Any]] = []
            self._editing_yt_videos: List[Dict[str, Any]] = []
            self._service_item_lookup: Dict[str, QTreeWidgetItem] = {}

            self._build_menus_and_toolbar()
            self._build_central_ui()
            self._build_statusbar()
            self._setup_shortcuts()
            self._apply_theme(self.current_theme, save=False)
            self._restore_ui_state()
            self._auto_load_default_file()

        # ---------------------------------------------------------------------
        # UI CONSTRUCTION
        # ---------------------------------------------------------------------
        def _build_menus_and_toolbar(self) -> None:
            mb = self.menuBar()

            # File Menu
            m_file = mb.addMenu("&File")
            for label, sc, fn in [
                ("New Empty Master Tree", None, self.action_new_file),
                ("Open JSON...", QKeySequence.StandardKey.Open, self.action_open_file),
                ("Save", QKeySequence.StandardKey.Save, self.action_save_file),
                ("Save As (Complete JSON)...", QKeySequence("Ctrl+Shift+S"), self.action_save_as),
                ("Create Instant Local Backup", None, self.action_create_backup),
            ]:
                a = QAction(label, self)
                if sc:
                    a.setShortcut(sc)
                a.triggered.connect(fn)
                m_file.addAction(a)

            self.m_recent = m_file.addMenu("Recent Files")
            self._rebuild_recent_menu()
            m_file.addSeparator()
            act_exit = QAction("Exit", self)
            act_exit.triggered.connect(self.close)
            m_file.addAction(act_exit)

            # Edit Menu
            m_edit = mb.addMenu("&Edit")
            self.act_undo = QAction("Undo", self)
            self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
            self.act_undo.triggered.connect(self.action_undo)
            self.act_redo = QAction("Redo", self)
            self.act_redo.setShortcut(QKeySequence.StandardKey.Redo)
            self.act_redo.triggered.connect(self.action_redo)
            m_edit.addAction(self.act_undo)
            m_edit.addAction(self.act_redo)
            m_edit.addSeparator()
            for label, fn in [
                ("+ Add Portal", self.crud_add_portal),
                ("+ Add Child to Selected", self.crud_add_child),
                ("Duplicate Selected Node", self.crud_duplicate_selected),
                ("Move / Reparent Selected Node...", self.crud_move_node_parent),
                ("Bulk Edit Checked Services...", self.action_bulk_edit_checked),
                ("Delete Selected Node", self.crud_delete_selected),
            ]:
                a = QAction(label, self)
                a.triggered.connect(fn)
                m_edit.addAction(a)

            # View & Tree Menu
            m_tree = mb.addMenu("&View && Tree")
            for label, fn in [
                ("Expand All", self.tree_expand_all),
                ("Collapse All", self.tree_collapse_all),
                ("Expand to Portals Only (Level 1)", lambda: self.tree_expand_to_depth(0)),
                ("Expand to Departments (Level 2)", lambda: self.tree_expand_to_depth(1)),
                ("Expand to Sub-Departments (Level 3)", lambda: self.tree_expand_to_depth(2)),
                ("---", None),
                ("Auto-Fit All Tree Columns", self.tree_autofit_columns),
                ("Reset Default Column Widths", self.tree_reset_columns),
                ("Check All Visible Services", lambda: self.tree_check_all(Qt.CheckState.Checked)),
                ("Uncheck All Services", lambda: self.tree_check_all(Qt.CheckState.Unchecked)),
                ("---", None),
                ("Toggle Light / Dark Theme", self.action_toggle_theme),
                ("Keyboard Shortcuts (F1)", self.action_show_shortcuts),
            ]:
                if label == "---":
                    m_tree.addSeparator()
                else:
                    a = QAction(label, self)
                    a.triggered.connect(fn)
                    m_tree.addAction(a)

            # Import / Export Menu
            m_io = mb.addMenu("&Import / Export")
            for label, fn in [
                ("Selective Import / Merge from JSON...", self.action_selective_import),
                ("Selective Export Checked Nodes -> JSON...", self.action_selective_export_json),
                ("Selective Export Checked Services -> CSV (Excel)...", lambda: self.action_export_csv(selective=True)),
                ("Selective Export Checked Services -> Printable HTML...", lambda: self.action_export_html(selective=True)),
                ("---", None),
                ("Complete Export Full Tree -> JSON...", self.action_save_as),
                ("Complete Export All Services -> CSV (Excel)...", lambda: self.action_export_csv(selective=False)),
                ("Complete Export All Services -> Printable HTML...", lambda: self.action_export_html(selective=False)),
            ]:
                if label == "---":
                    m_io.addSeparator()
                else:
                    a = QAction(label, self)
                    a.triggered.connect(fn)
                    m_io.addAction(a)

            # Toolbar
            tb = QToolBar("Main Toolbar")
            tb.setMovable(False)
            self.addToolBar(tb)

            def add_tb(text: str, slot, tip: str = ""):
                act = QAction(text, self)
                act.setToolTip(tip or text)
                act.triggered.connect(slot)
                tb.addAction(act)
                return act

            add_tb("📂 Open", self.action_open_file, "Open JSON File (Ctrl+O)")
            add_tb("💾 Save", self.action_save_file, "Save JSON File (Ctrl+S)")
            add_tb("🛡 Backup", self.action_create_backup, "Save timestamped local backup into ./backups/")
            tb.addSeparator()
            self.tb_undo = add_tb("↩ Undo", self.action_undo, "Undo (Ctrl+Z)")
            self.tb_redo = add_tb("↪ Redo", self.action_redo, "Redo (Ctrl+Y)")
            tb.addSeparator()
            add_tb("⬇ Selective Import", self.action_selective_import, "Import & merge selected items from another JSON")
            add_tb("⬆ Export Checked JSON", self.action_selective_export_json, "Export ONLY checked tree items to JSON")
            add_tb("📊 Export CSV", lambda: self.action_export_csv(selective=False), "Export complete tree as flat Excel CSV")
            add_tb("🖨 Print Checklist", lambda: self.action_export_html(selective=True), "Export checked services as printable bilingual HTML")
            tb.addSeparator()
            add_tb("📋 WhatsApp Copy", self.action_copy_whatsapp_checklist, "Copy current service checklist (EN + Marathi) for WhatsApp")
            add_tb("✏ Bulk Edit", self.action_bulk_edit_checked, "Bulk update Fee/RTS/Officer for checked services")
            self.tb_theme = add_tb("🌓 Theme", self.action_toggle_theme, "Switch Light / Dark Mode")

        def _build_central_ui(self) -> None:
            self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
            self.setCentralWidget(self.main_splitter)

            # ---------------- LEFT PANE ----------------
            left_widget = QWidget()
            left_layout = QVBoxLayout(left_widget)
            left_layout.setContentsMargins(8, 8, 4, 8)
            left_layout.setSpacing(6)

            # Search row
            search_row = QHBoxLayout()
            self.search_input = QLineEdit()
            self.search_input.setPlaceholderText("🔍 Search EN / मराठी / ID / Officer / Docs... (Ctrl+F)")
            self.search_input.textChanged.connect(self.apply_tree_filters)
            self.match_count_lbl = QLabel("")
            self.match_count_lbl.setStyleSheet("font-size:11px;font-weight:700;color:#2563EB;padding:0 4px;")
            btn_clr = QPushButton("✕")
            btn_clr.setFixedWidth(28)
            btn_clr.clicked.connect(lambda: self.search_input.clear())
            search_row.addWidget(self.search_input, 1)
            search_row.addWidget(self.match_count_lbl)
            search_row.addWidget(btn_clr)
            left_layout.addLayout(search_row)

            # Filter + Language row
            filter_row = QHBoxLayout()
            self.filter_combo = QComboBox()
            self.filter_combo.addItems([
                "Filter: All Services",
                "Has YouTube Tutorials",
                "Missing YouTube Tutorials (Audit)",
                "Free Govt Fee (₹0)",
                "Paid Govt Fee (> ₹0)",
                "Has Prerequisite Services",
                "Checked Items Only",
            ])
            self.filter_combo.currentIndexChanged.connect(self.apply_tree_filters)

            self.lang_combo = QComboBox()
            self.lang_combo.addItems(["Lang: EN", "Lang: मराठी", "Lang: EN + मराठी"])
            self.lang_combo.setToolTip("Display language inside the tree")
            self.lang_combo.currentIndexChanged.connect(lambda: self.rebuild_tree())
            filter_row.addWidget(self.filter_combo, 2)
            filter_row.addWidget(self.lang_combo, 1)
            left_layout.addLayout(filter_row)

            # Expand / Collapse / Fit / Wrap / Check bar
            tctrl = QHBoxLayout()
            tctrl.setSpacing(4)
            btn_exp = QPushButton("Expand")
            btn_col = QPushButton("Collapse")
            btn_fit = QPushButton("↔ Fit Cols")
            btn_fit.setToolTip("Auto-fit every column width to show complete service names (use horizontal scrollbar)")
            self.btn_wrap = QPushButton("↩ Wrap")
            self.btn_wrap.setCheckable(True)
            self.btn_wrap.setToolTip("Wrap long service names onto multiple lines so full names are visible without scrolling")
            btn_chk_all = QPushButton("☑ All")
            btn_chk_none = QPushButton("☐ None")

            btn_exp.clicked.connect(self.tree_expand_all)
            btn_col.clicked.connect(self.tree_collapse_all)
            btn_fit.clicked.connect(self.tree_autofit_columns)
            self.btn_wrap.toggled.connect(self.tree_set_word_wrap)
            btn_chk_all.clicked.connect(lambda: self.tree_check_all(Qt.CheckState.Checked))
            btn_chk_none.clicked.connect(lambda: self.tree_check_all(Qt.CheckState.Unchecked))

            for b in (btn_exp, btn_col, btn_fit, self.btn_wrap, btn_chk_all, btn_chk_none):
                b.setStyleSheet("padding:4px 7px;font-size:12px;")
                tctrl.addWidget(b)
            left_layout.addLayout(tctrl)

            # Main Tree Widget — ALL columns interactive & draggable + smooth horizontal scroll!
            self.tree = QTreeWidget()
            self.tree.setHeaderLabels(["Service Hierarchy (Drag Column Lines to Resize)", "Type", "Fee / Info", "YT"])
            self.tree.setAlternatingRowColors(True)
            self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.tree.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            self.tree.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            self.tree.setUniformRowHeights(False)
            configure_interactive_header(self.tree.header(), [370, 74, 80, 52], stretch_last=False, min_width=40)
            self.tree.header().sectionDoubleClicked.connect(self.tree.resizeColumnToContents)

            self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.tree.customContextMenuRequested.connect(self._show_tree_context_menu)
            self.tree.currentItemChanged.connect(self._on_tree_selection_changed)
            self.tree.itemChanged.connect(self._on_tree_item_check_changed)
            left_layout.addWidget(self.tree)

            # Tree CRUD Bar
            crud_row = QHBoxLayout()
            crud_row.setSpacing(4)
            btn_add_p = QPushButton("+ Portal")
            btn_add_p.setProperty("class", "primary")
            btn_add_c = QPushButton("+ Child")
            btn_add_c.setProperty("class", "success")
            btn_dup = QPushButton("Clone")
            btn_move = QPushButton("Move")
            btn_move.setToolTip("Move/Reparent selected node to another Portal/Dept/Sub-Dept")
            btn_up = QPushButton("↑")
            btn_dn = QPushButton("↓")
            btn_del = QPushButton("Delete")
            btn_del.setProperty("class", "danger")
            btn_up.setFixedWidth(30)
            btn_dn.setFixedWidth(30)

            btn_add_p.clicked.connect(self.crud_add_portal)
            btn_add_c.clicked.connect(self.crud_add_child)
            btn_dup.clicked.connect(self.crud_duplicate_selected)
            btn_move.clicked.connect(self.crud_move_node_parent)
            btn_up.clicked.connect(lambda: self.crud_move_sibling(-1))
            btn_dn.clicked.connect(lambda: self.crud_move_sibling(1))
            btn_del.clicked.connect(self.crud_delete_selected)

            for b in (btn_add_p, btn_add_c, btn_dup, btn_move, btn_up, btn_dn, btn_del):
                crud_row.addWidget(b)
            left_layout.addLayout(crud_row)

            # ---------------- RIGHT PANE ----------------
            self.right_tabs = QTabWidget()
            self._build_editor_tab()
            self._build_preview_tab()
            self._build_analytics_tab()
            self._build_raw_json_tab()

            self.main_splitter.addWidget(left_widget)
            self.main_splitter.addWidget(self.right_tabs)
            self.main_splitter.setSizes([600, 880])

        def _build_editor_tab(self) -> None:
            container = QWidget()
            v = QVBoxLayout(container)
            v.setContentsMargins(8, 8, 8, 8)

            hdr = QHBoxLayout()
            self.editor_title_lbl = QLabel("Select a node in the tree to edit")
            self.editor_title_lbl.setWordWrap(True)
            self.editor_title_lbl.setStyleSheet("font-size:14px;font-weight:700;")
            hdr.addWidget(self.editor_title_lbl, 1)

            self.editor_dirty_badge = QLabel("")
            self.editor_dirty_badge.setStyleSheet("color:#D97706;font-weight:700;padding-right:6px;")
            hdr.addWidget(self.editor_dirty_badge)

            self.btn_revert_node = QPushButton("Revert")
            self.btn_revert_node.clicked.connect(self.reload_current_editor)
            self.btn_apply_node = QPushButton("✓ Apply Node Changes")
            self.btn_apply_node.setProperty("class", "primary")
            self.btn_apply_node.clicked.connect(self.apply_current_editor_changes)
            hdr.addWidget(self.btn_revert_node)
            hdr.addWidget(self.btn_apply_node)
            v.addLayout(hdr)

            self.editor_stack = QStackedWidget()
            v.addWidget(self.editor_stack)

            # Index 0: Empty
            p0 = QLabel("Select any Root, Portal, Department, Sub-Department, or Service from the left tree.")
            p0.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.editor_stack.addWidget(p0)

            # Index 1: Root Metadata
            root_scroll = QScrollArea()
            root_scroll.setWidgetResizable(True)
            root_w = QWidget()
            root_f = QFormLayout(root_w)
            self.root_schema_edit = QLineEdit()
            self.root_region_edit = QLineEdit()
            self.root_updated_edit = QLineEdit()
            self.root_min_views_spin = QSpinBox()
            self.root_min_views_spin.setRange(0, 10_000_000)
            self.root_min_views_spin.setSingleStep(5000)
            self.root_specs_edit = QPlainTextEdit()
            self.root_specs_edit.setFont(make_mono_font(10))
            self.root_specs_edit.setMinimumHeight(200)
            root_f.addRow("Schema Version:", self.root_schema_edit)
            root_f.addRow("Region:", self.root_region_edit)
            root_f.addRow("Last Updated:", self.root_updated_edit)
            root_f.addRow("Min YouTube Views Policy:", self.root_min_views_spin)
            root_f.addRow("Global Upload Specs (JSON):", self.root_specs_edit)
            root_scroll.setWidget(root_w)
            self.editor_stack.addWidget(root_scroll)

            # Index 2: Portal
            portal_scroll = QScrollArea()
            portal_scroll.setWidgetResizable(True)
            portal_w = QWidget()
            pf = QFormLayout(portal_w)
            self.p_id_edit = QLineEdit()
            self.p_en_edit = QLineEdit()
            self.p_mr_edit = QLineEdit()
            self.p_url_edit = QLineEdit()
            btn_p_url = QPushButton("Open 🌐")
            btn_p_url.clicked.connect(lambda: webbrowser.open(self.p_url_edit.text().strip()) if self.p_url_edit.text().strip() else None)
            p_url_row = QHBoxLayout()
            p_url_row.addWidget(self.p_url_edit)
            p_url_row.addWidget(btn_p_url)
            self.p_level_edit = QLineEdit()
            self.p_helpline_edit = QLineEdit()
            self.p_update_edit = QTextEdit()
            self.p_update_edit.setMaximumHeight(80)
            self.p_auth_list = SimpleListEditorWidget(on_change=self._mark_editor_dirty)
            self.p_appeal_list = SimpleListEditorWidget(on_change=self._mark_editor_dirty)

            pf.addRow("Portal ID*:", self.p_id_edit)
            pf.addRow("Portal Name (EN)*:", self.p_en_edit)
            pf.addRow("Portal Name (Marathi):", self.p_mr_edit)
            pf.addRow("Official URL:", p_url_row)
            pf.addRow("Level (State/Central):", self.p_level_edit)
            pf.addRow("Helpline:", self.p_helpline_edit)
            pf.addRow("Critical 2026 Update:", self.p_update_edit)
            pf.addRow("Auth Modes:", self.p_auth_list)
            pf.addRow("RTS Appeal Hierarchy:", self.p_appeal_list)
            portal_scroll.setWidget(portal_w)
            self.editor_stack.addWidget(portal_scroll)

            # Index 3: Department
            dept_w = QWidget()
            df = QFormLayout(dept_w)
            self.d_id_edit = QLineEdit()
            self.d_en_edit = QLineEdit()
            self.d_mr_edit = QLineEdit()
            df.addRow("Department ID*:", self.d_id_edit)
            df.addRow("Department Name (EN)*:", self.d_en_edit)
            df.addRow("Department Name (Marathi):", self.d_mr_edit)
            self.editor_stack.addWidget(dept_w)

            # Index 4: Sub-Department
            sub_w = QWidget()
            sf = QFormLayout(sub_w)
            self.sd_id_edit = QLineEdit()
            self.sd_en_edit = QLineEdit()
            self.sd_mr_edit = QLineEdit()
            sf.addRow("Sub-Department ID*:", self.sd_id_edit)
            sf.addRow("Sub-Department Name (EN)*:", self.sd_en_edit)
            sf.addRow("Sub-Department Name (Marathi):", self.sd_mr_edit)
            self.editor_stack.addWidget(sub_w)

            # Index 5: Rich Service Editor
            svc_tabs = QTabWidget()

            st_gen_scroll = QScrollArea()
            st_gen_scroll.setWidgetResizable(True)
            st_gen = QWidget()
            gf = QFormLayout(st_gen)
            self.s_id_edit = QLineEdit()
            self.s_en_edit = QLineEdit()
            self.s_mr_edit = QLineEdit()
            self.s_url_edit = QLineEdit()
            self.s_url_edit.setPlaceholderText("Optional direct URL (falls back to Portal URL if empty)")
            btn_s_url = QPushButton("Open 🌐")
            btn_s_url.clicked.connect(lambda: webbrowser.open(self.s_url_edit.text().strip()) if self.s_url_edit.text().strip() else None)
            s_url_row = QHBoxLayout()
            s_url_row.addWidget(self.s_url_edit)
            s_url_row.addWidget(btn_s_url)

            self.s_rts_spin = QSpinBox()
            self.s_rts_spin.setRange(0, 365)
            self.s_fee_spin = QDoubleSpinBox()
            self.s_fee_spin.setRange(0.0, 100000.0)
            self.s_fee_spin.setDecimals(2)
            self.s_fee_spin.setPrefix("₹ ")
            self.s_officer_edit = QLineEdit()
            self.s_validity_edit = QLineEdit()

            prereq_row = QHBoxLayout()
            self.s_prereq_edit = QLineEdit()
            self.s_prereq_edit.setPlaceholderText("Comma-separated service_ids (or click Pick...)")
            btn_pick_prereq = QPushButton("Pick...")
            btn_pick_prereq.clicked.connect(self._pick_prerequisites)
            prereq_row.addWidget(self.s_prereq_edit)
            prereq_row.addWidget(btn_pick_prereq)

            gf.addRow("Service ID*:", self.s_id_edit)
            gf.addRow("Service Name (EN)*:", self.s_en_edit)
            gf.addRow("Service Name (Marathi):", self.s_mr_edit)
            gf.addRow("Direct Portal URL:", s_url_row)
            gf.addRow("RTS Time Limit (Days):", self.s_rts_spin)
            gf.addRow("Govt Fee (INR):", self.s_fee_spin)
            gf.addRow("Designated Officer:", self.s_officer_edit)
            gf.addRow("Validity:", self.s_validity_edit)
            gf.addRow("Prerequisite Services:", prereq_row)
            st_gen_scroll.setWidget(st_gen)
            svc_tabs.addTab(st_gen_scroll, "General & RTS")

            # Sub-tab 5.2: Document Checklist (Interactive Resizable Columns!)
            st_docs = QWidget()
            dv = QVBoxLayout(st_docs)
            self.doc_groups_table = QTableWidget(0, 4)
            self.doc_groups_table.setHorizontalHeaderLabels(["Group Name (EN / MR)", "Rule", "Display Rule", "Docs"])
            configure_interactive_header(self.doc_groups_table.horizontalHeader(), [280, 130, 260, 60], stretch_last=False)
            self.doc_groups_table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            self.doc_groups_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.doc_groups_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.doc_groups_table.itemDoubleClicked.connect(self._edit_doc_group)
            dv.addWidget(self.doc_groups_table)

            doc_btn_row = QHBoxLayout()
            b_dg_add = QPushButton("+ Add Doc Group")
            b_dg_add.setProperty("class", "success")
            b_dg_edit = QPushButton("Edit Selected Group")
            b_dg_del = QPushButton("Delete Group")
            b_dg_del.setProperty("class", "danger")
            b_dg_up = QPushButton("↑")
            b_dg_dn = QPushButton("↓")
            b_dg_up.setFixedWidth(34)
            b_dg_dn.setFixedWidth(34)
            b_dg_add.clicked.connect(self._add_doc_group)
            b_dg_edit.clicked.connect(self._edit_doc_group)
            b_dg_del.clicked.connect(self._delete_doc_group)
            b_dg_up.clicked.connect(lambda: self._move_doc_group(-1))
            b_dg_dn.clicked.connect(lambda: self._move_doc_group(1))
            for b in (b_dg_add, b_dg_edit, b_dg_del, b_dg_up, b_dg_dn):
                doc_btn_row.addWidget(b)
            doc_btn_row.addStretch()
            dv.addLayout(doc_btn_row)
            svc_tabs.addTab(st_docs, "Documents (doc_list)")

            # Sub-tab 5.3: Steps, Rejections & Tips
            st_steps = QWidget()
            stv = QVBoxLayout(st_steps)
            self.s_steps_editor = SimpleListEditorWidget(
                "Navigation Tree Steps (Step-by-Step):", allow_renumber=True, on_change=self._mark_editor_dirty
            )
            stv.addWidget(self.s_steps_editor, 2)

            tips_split = QSplitter(Qt.Orientation.Horizontal)
            self.s_reject_editor = SimpleListEditorWidget("Common Rejection Reasons:", on_change=self._mark_editor_dirty)
            self.s_tips_editor = SimpleListEditorWidget("Operator Pro Tips:", on_change=self._mark_editor_dirty)
            tips_split.addWidget(self.s_reject_editor)
            tips_split.addWidget(self.s_tips_editor)
            stv.addWidget(tips_split, 1)
            svc_tabs.addTab(st_steps, "Steps, Rejections & Tips")

            # Sub-tab 5.4: YouTube Tutorials (Interactive Resizable Columns!)
            st_yt = QWidget()
            ytv = QVBoxLayout(st_yt)
            self.yt_table = QTableWidget(0, 5)
            self.yt_table.setHorizontalHeaderLabels(["Channel", "Title", "Views", "Published", "URL"])
            configure_interactive_header(self.yt_table.horizontalHeader(), [140, 280, 90, 95, 220], stretch_last=False)
            self.yt_table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            self.yt_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.yt_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.yt_table.itemDoubleClicked.connect(self._edit_yt_video)
            ytv.addWidget(self.yt_table)

            yt_btn_row = QHBoxLayout()
            b_yt_add = QPushButton("+ Add Video")
            b_yt_add.setProperty("class", "success")
            b_yt_edit = QPushButton("Edit Video")
            b_yt_open = QPushButton("▶ Watch in Browser")
            b_yt_open.setProperty("class", "primary")
            b_yt_del = QPushButton("Delete Video")
            b_yt_del.setProperty("class", "danger")
            b_yt_add.clicked.connect(self._add_yt_video)
            b_yt_edit.clicked.connect(self._edit_yt_video)
            b_yt_open.clicked.connect(self._open_selected_yt_video)
            b_yt_del.clicked.connect(self._delete_yt_video)
            for b in (b_yt_add, b_yt_edit, b_yt_open, b_yt_del):
                yt_btn_row.addWidget(b)
            yt_btn_row.addStretch()
            ytv.addLayout(yt_btn_row)
            svc_tabs.addTab(st_yt, "YouTube Tutorials")

            self.editor_stack.addWidget(svc_tabs)
            self.right_tabs.addTab(container, "✏ Visual Editor")

            # Connect dirty-tracking signals on all editor inputs
            for w in (
                self.root_schema_edit, self.root_region_edit, self.root_updated_edit,
                self.p_id_edit, self.p_en_edit, self.p_mr_edit, self.p_url_edit, self.p_level_edit, self.p_helpline_edit,
                self.d_id_edit, self.d_en_edit, self.d_mr_edit,
                self.sd_id_edit, self.sd_en_edit, self.sd_mr_edit,
                self.s_id_edit, self.s_en_edit, self.s_mr_edit, self.s_url_edit, self.s_officer_edit, self.s_validity_edit, self.s_prereq_edit,
            ):
                w.textEdited.connect(self._mark_editor_dirty)
            self.root_min_views_spin.valueChanged.connect(self._mark_editor_dirty)
            self.s_rts_spin.valueChanged.connect(self._mark_editor_dirty)
            self.s_fee_spin.valueChanged.connect(self._mark_editor_dirty)
            self.root_specs_edit.textChanged.connect(self._mark_editor_dirty)
            self.p_update_edit.textChanged.connect(self._mark_editor_dirty)

        def _build_preview_tab(self) -> None:
            w = QWidget()
            v = QVBoxLayout(w)
            bar = QHBoxLayout()
            bar.addWidget(QLabel("Formatted Bilingual Reader (Links are clickable)"))
            bar.addStretch()
            btn_wa = QPushButton("📋 Copy WhatsApp Checklist")
            btn_wa.setProperty("class", "success")
            btn_wa.clicked.connect(self.action_copy_whatsapp_checklist)
            btn_exp_card = QPushButton("🖨 Export Current Service to HTML")
            btn_exp_card.clicked.connect(self._export_single_service_html)
            bar.addWidget(btn_wa)
            bar.addWidget(btn_exp_card)
            v.addLayout(bar)

            self.preview_browser = QTextBrowser()
            self.preview_browser.setOpenExternalLinks(True)
            v.addWidget(self.preview_browser)
            self.right_tabs.addTab(w, "👁 Bilingual Preview")

        def _build_analytics_tab(self) -> None:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            w = QWidget()
            v = QVBoxLayout(w)
            v.setSpacing(12)

            top = QHBoxLayout()
            lbl = QLabel("Master Tree Analytics & Schema Audit")
            lbl.setStyleSheet("font-size:16px;font-weight:700;")
            btn_ref = QPushButton("↻ Refresh Analysis")
            btn_ref.clicked.connect(self.refresh_analytics)
            top.addWidget(lbl)
            top.addStretch()
            top.addWidget(btn_ref)
            v.addLayout(top)

            kpi_grid = QGridLayout()
            self.kpi_labels: Dict[str, QLabel] = {}
            kpi_defs = [
                ("portals", "Portals"),
                ("departments", "Departments"),
                ("sub_departments", "Sub-Departments"),
                ("services", "Total Services"),
                ("doc_groups", "Doc Rule Groups"),
                ("yt_coverage", "YT Coverage"),
                ("free_paid", "Free / Paid"),
                ("avg_rts", "Avg RTS / Fee"),
            ]
            for idx, (key, title) in enumerate(kpi_defs):
                card = QFrame()
                card.setProperty("class", "kpi_card")
                cl = QVBoxLayout(card)
                t_lbl = QLabel(title)
                t_lbl.setStyleSheet("font-size:11px;color:#64748B;font-weight:600;")
                v_lbl = QLabel("0")
                v_lbl.setStyleSheet("font-size:19px;font-weight:700;")
                cl.addWidget(t_lbl)
                cl.addWidget(v_lbl)
                kpi_grid.addWidget(card, idx // 4, idx % 4)
                self.kpi_labels[key] = v_lbl
            v.addLayout(kpi_grid)

            gb_p = QGroupBox("Portal-Wise Breakdown (Drag column lines to resize)")
            gpl = QVBoxLayout(gb_p)
            self.portal_stats_table = QTableWidget(0, 7)
            self.portal_stats_table.setHorizontalHeaderLabels(
                ["Portal", "Depts", "Sub-Depts", "Services", "Doc Groups", "YT Coverage", "Avg RTS Days"]
            )
            configure_interactive_header(self.portal_stats_table.horizontalHeader(), [310, 60, 78, 70, 82, 115, 95], stretch_last=False)
            self.portal_stats_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.portal_stats_table.setMinimumHeight(210)
            gpl.addWidget(self.portal_stats_table)
            v.addWidget(gb_p)

            self.rule_summary_lbl = QLabel("")
            self.rule_summary_lbl.setStyleSheet(
                "background:#EFF6FF;border:1px solid #BFDBFE;border-radius:6px;padding:8px 12px;font-weight:600;color:#1E3A8A;"
            )
            v.addWidget(self.rule_summary_lbl)

            gb_a = QGroupBox("Completeness, Broken-Link & Schema Audit (Double-click row to jump)")
            gal = QVBoxLayout(gb_a)
            self.audit_table = QTableWidget(0, 4)
            self.audit_table.setHorizontalHeaderLabels(["Severity", "Portal", "Service", "Finding"])
            configure_interactive_header(self.audit_table.horizontalHeader(), [80, 190, 240, 310], stretch_last=False)
            self.audit_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.audit_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.audit_table.setMinimumHeight(230)
            self.audit_table.itemDoubleClicked.connect(self._jump_to_audit_service)
            gal.addWidget(self.audit_table)
            v.addWidget(gb_a)

            scroll.setWidget(w)
            self.right_tabs.addTab(scroll, "📊 Analytics & Audit")

        def _build_raw_json_tab(self) -> None:
            w = QWidget()
            v = QVBoxLayout(w)

            bar = QHBoxLayout()
            self.rb_json_node = QRadioButton("Selected Node JSON")
            self.rb_json_full = QRadioButton("Entire File JSON")
            self.rb_json_node.setChecked(True)
            self.rb_json_node.toggled.connect(self.refresh_raw_json_view)

            btn_fmt = QPushButton("Prettify")
            btn_val = QPushButton("Validate JSON")
            btn_copy = QPushButton("Copy")
            btn_apply_raw = QPushButton("✓ Apply Raw JSON")
            btn_apply_raw.setProperty("class", "primary")

            btn_fmt.clicked.connect(self._prettify_raw_json)
            btn_val.clicked.connect(self._validate_raw_json)
            btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.raw_json_edit.toPlainText()))
            btn_apply_raw.clicked.connect(self._apply_raw_json)

            bar.addWidget(self.rb_json_node)
            bar.addWidget(self.rb_json_full)
            bar.addStretch()
            for b in (btn_fmt, btn_val, btn_copy, btn_apply_raw):
                bar.addWidget(b)
            v.addLayout(bar)

            self.raw_json_edit = QPlainTextEdit()
            self.raw_json_edit.setFont(make_mono_font(10))
            v.addWidget(self.raw_json_edit)

            self.right_tabs.addTab(w, "{ } Raw JSON")

        def _build_statusbar(self) -> None:
            sb = QStatusBar()
            self.setStatusBar(sb)
            self.sb_file = QLabel("No file loaded")
            self.sb_counts = QLabel("")
            self.sb_checked = QLabel("Checked: 0")
            self.sb_checked.setStyleSheet("color:#2563EB;font-weight:700;padding-right:10px;")
            sb.addWidget(self.sb_file, 1)
            sb.addPermanentWidget(self.sb_counts)
            sb.addPermanentWidget(self.sb_checked)

        def _setup_shortcuts(self) -> None:
            QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: (self.search_input.setFocus(), self.search_input.selectAll()))
            QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.apply_current_editor_changes)
            QShortcut(QKeySequence("F1"), self, activated=self.action_show_shortcuts)
            QShortcut(QKeySequence(Qt.Key.Key_Delete), self.tree, activated=self.crud_delete_selected)

        # ---------------------------------------------------------------------
        # THEME, PERSISTENCE & RECENT FILES
        # ---------------------------------------------------------------------
        def _apply_theme(self, theme: str, save: bool = True) -> None:
            self.current_theme = theme
            pal, qss = build_theme(theme)
            app = QApplication.instance()
            if app:
                app.setPalette(pal)
                app.setStyleSheet(qss)
            if save:
                self.settings.setValue("theme", theme)

        def action_toggle_theme(self) -> None:
            self._apply_theme("dark" if self.current_theme == "light" else "light", save=True)

        def action_show_shortcuts(self) -> None:
            QMessageBox.information(
                self,
                "Keyboard Shortcuts",
                "• Ctrl+O — Open JSON file\n"
                "• Ctrl+S — Save JSON file\n"
                "• Ctrl+Shift+S — Save As (Complete JSON)\n"
                "• Ctrl+Z / Ctrl+Y — Undo / Redo (40 steps)\n"
                "• Ctrl+F — Search Tree (EN / मराठी / Docs)\n"
                "• Ctrl+Enter — Apply Node Editor Changes\n"
                "• Delete — Delete Selected Tree Node\n"
                "• Double-click Header Divider — Auto-Fit that Column\n"
                "• F1 — Show Shortcuts",
            )

        def _save_ui_state(self) -> None:
            self.settings.setValue("geometry", self.saveGeometry())
            self.settings.setValue("splitter", self.main_splitter.saveState())
            self.settings.setValue("tree_header", self.tree.header().saveState())
            self.settings.setValue("word_wrap", self.btn_wrap.isChecked())
            self.settings.setValue("lang_mode", self.lang_combo.currentIndex())

        def _restore_ui_state(self) -> None:
            geom = self.settings.value("geometry")
            if isinstance(geom, QByteArray):
                self.restoreGeometry(geom)
            sp = self.settings.value("splitter")
            if isinstance(sp, QByteArray):
                self.main_splitter.restoreState(sp)
            th = self.settings.value("tree_header")
            if isinstance(th, QByteArray):
                self.tree.header().restoreState(th)
                # Keep all sections interactive even after restore
                self.tree.header().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
                self.tree.header().setStretchLastSection(False)
            wrap_val = str(self.settings.value("word_wrap", "false")).lower() == "true"
            self.btn_wrap.setChecked(wrap_val)
            lang_idx = int(self.settings.value("lang_mode", 0) or 0)
            if 0 <= lang_idx < self.lang_combo.count():
                self.lang_combo.setCurrentIndex(lang_idx)

        def _record_recent_file(self, filepath: str) -> None:
            recents = self.settings.value("recent_files", [])
            if not isinstance(recents, list):
                recents = []
            fp = str(Path(filepath).resolve())
            recents = [r for r in recents if r != fp]
            recents.insert(0, fp)
            self.settings.setValue("recent_files", recents[:8])
            self._rebuild_recent_menu()

        def _rebuild_recent_menu(self) -> None:
            self.m_recent.clear()
            recents = self.settings.value("recent_files", [])
            if not isinstance(recents, list) or not recents:
                a = QAction("(No recent files)", self)
                a.setEnabled(False)
                self.m_recent.addAction(a)
                return
            for fp in recents:
                act = QAction(fp, self)
                act.triggered.connect(lambda _chk=False, p=fp: self._load_file(p))
                self.m_recent.addAction(act)

        # ---------------------------------------------------------------------
        # UNSAVED EDITOR GUARD & HISTORY
        # ---------------------------------------------------------------------
        def _mark_editor_dirty(self, *_args) -> None:
            if self._loading_editor:
                return
            self._editor_dirty = True
            self.editor_dirty_badge.setText("● Unapplied Edits")

        def _clear_editor_dirty(self) -> None:
            self._editor_dirty = False
            self.editor_dirty_badge.setText("")

        def _push_undo_snapshot(self) -> None:
            self.undo_stack.append(copy.deepcopy(self.data))
            if len(self.undo_stack) > self.max_history:
                self.undo_stack.pop(0)
            self.redo_stack.clear()
            self._mark_dirty(True)
            self._update_history_buttons()

        def _update_history_buttons(self) -> None:
            self.act_undo.setEnabled(bool(self.undo_stack))
            self.tb_undo.setEnabled(bool(self.undo_stack))
            self.act_redo.setEnabled(bool(self.redo_stack))
            self.tb_redo.setEnabled(bool(self.redo_stack))

        def _mark_dirty(self, dirty: bool) -> None:
            self.is_dirty = dirty
            fname = Path(self.current_filepath).name if self.current_filepath else "Untitled"
            star = " *" if dirty else ""
            self.setWindowTitle(f"{fname}{star} — Maharashtra Gov Services Tree Studio v2.0")
            self.sb_file.setText(f"{self.current_filepath or 'Unsaved Buffer'}{star}")

        def action_undo(self) -> None:
            if not self.undo_stack:
                return
            self.redo_stack.append(copy.deepcopy(self.data))
            self.data = self.undo_stack.pop()
            self._mark_dirty(True)
            self._update_history_buttons()
            self._clear_editor_dirty()
            self.rebuild_tree()
            self.refresh_analytics()
            self.statusBar().showMessage("Undid last change.", 3000)

        def action_redo(self) -> None:
            if not self.redo_stack:
                return
            self.undo_stack.append(copy.deepcopy(self.data))
            self.data = self.redo_stack.pop()
            self._mark_dirty(True)
            self._update_history_buttons()
            self._clear_editor_dirty()
            self.rebuild_tree()
            self.refresh_analytics()
            self.statusBar().showMessage("Redid change.", 3000)

        def _auto_load_default_file(self) -> None:
            candidates = [
                Path.cwd() / DEFAULT_FILENAME,
                Path(__file__).resolve().parent / DEFAULT_FILENAME,
            ]
            for c in candidates:
                if c.exists():
                    self._load_file(str(c))
                    return
            self.rebuild_tree()
            self.refresh_analytics()
            self._update_history_buttons()

        def _load_file(self, filepath: str) -> None:
            if not Path(filepath).exists():
                QMessageBox.warning(self, "File Not Found", f"File does not exist:\n{filepath}")
                return
            try:
                loaded = TreeDataEngine.load_json(filepath)
            except Exception as exc:
                QMessageBox.critical(self, "Error Loading JSON", f"Could not load file:\n{exc}")
                return
            self.data = loaded
            self.current_filepath = filepath
            self.undo_stack.clear()
            self.redo_stack.clear()
            self._clear_editor_dirty()
            self._mark_dirty(False)
            self._update_history_buttons()
            self._record_recent_file(filepath)
            self.rebuild_tree()
            self.refresh_analytics()
            self.tree_expand_to_depth(1)
            self.statusBar().showMessage(f"Loaded {filepath}", 5000)

        def action_new_file(self) -> None:
            if not self._confirm_discard_if_dirty():
                return
            self.data = TreeDataEngine.create_empty_document()
            self.current_filepath = None
            self.undo_stack.clear()
            self.redo_stack.clear()
            self._clear_editor_dirty()
            self._mark_dirty(True)
            self._update_history_buttons()
            self.rebuild_tree()
            self.refresh_analytics()

        def action_open_file(self) -> None:
            if not self._confirm_discard_if_dirty():
                return
            path, _ = QFileDialog.getOpenFileName(self, "Open Services JSON", "", "JSON Files (*.json);;All Files (*)")
            if path:
                self._load_file(path)

        def action_save_file(self) -> None:
            if self._editor_dirty:
                self.apply_current_editor_changes()
            if not self.current_filepath:
                self.action_save_as()
                return
            try:
                TreeDataEngine.save_json(self.data, self.current_filepath)
                self._mark_dirty(False)
                self._record_recent_file(self.current_filepath)
                self.statusBar().showMessage(f"Saved successfully to {self.current_filepath}", 4000)
            except Exception as exc:
                QMessageBox.critical(self, "Save Error", str(exc))

        def action_save_as(self) -> None:
            if self._editor_dirty:
                self.apply_current_editor_changes()
            default = self.current_filepath or DEFAULT_FILENAME
            path, _ = QFileDialog.getSaveFileName(self, "Save Complete JSON As", default, "JSON Files (*.json)")
            if not path:
                return
            try:
                TreeDataEngine.save_json(self.data, path)
                self.current_filepath = path
                self._mark_dirty(False)
                self._record_recent_file(path)
                self.statusBar().showMessage(f"Exported complete JSON to {path}", 5000)
            except Exception as exc:
                QMessageBox.critical(self, "Save Error", str(exc))

        def action_create_backup(self) -> None:
            try:
                bpath = TreeDataEngine.create_local_backup(self.data, self.current_filepath)
                QMessageBox.information(self, "Backup Created", f"Local timestamped backup saved:\n{bpath}")
            except Exception as exc:
                QMessageBox.critical(self, "Backup Failed", str(exc))

        def _confirm_discard_if_dirty(self) -> bool:
            if not (self.is_dirty or self._editor_dirty):
                return True
            resp = QMessageBox.question(
                self,
                "Unsaved Changes",
                "You have unsaved changes. Save before continuing?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            )
            if resp == QMessageBox.StandardButton.Save:
                self.action_save_file()
                return not self.is_dirty
            return resp == QMessageBox.StandardButton.Discard

        def closeEvent(self, event) -> None:
            if self._confirm_discard_if_dirty():
                self._save_ui_state()
                event.accept()
            else:
                event.ignore()

        # ---------------------------------------------------------------------
        # TREE RENDERING, FULL-NAME DISPLAY & FILTERS
        # ---------------------------------------------------------------------
        def _format_node_label(self, icon: str, en: str, mr: str) -> str:
            mode = self.lang_combo.currentIndex()
            en = (en or "").strip()
            mr = (mr or "").strip()
            if mode == 1 and mr:
                return f"{icon} {mr}"
            if mode == 2 and mr:
                return f"{icon} {en} — {mr}"
            return f"{icon} {en or mr or '(Unnamed)'}"

        def rebuild_tree(self, select_target_id: Optional[str] = None) -> None:
            prev_checked = self.get_checked_ids()[0]

            with QSignalBlocker(self.tree):
                self.tree.clear()
                self._service_item_lookup.clear()

                root_item = QTreeWidgetItem(self.tree, [
                    f"📁 Master Tree ({self.data.get('region', 'Maharashtra')})",
                    "Root",
                    f"v{self.data.get('schema_version', '2.0')}",
                    "",
                ])
                root_item.setData(0, Qt.ItemDataRole.UserRole, ("root", self.data, {}))
                f_bold = root_item.font(0)
                f_bold.setBold(True)
                root_item.setFont(0, f_bold)

                item_to_select = root_item

                for p in self.data.get("portals", []):
                    p_svcs = sum(len(sd.get("services", [])) for d in p.get("departments", []) for sd in d.get("sub_departments", []))
                    p_label = self._format_node_label("🌐", p.get("portal_name_en", ""), p.get("portal_name_mr", ""))
                    p_item = QTreeWidgetItem(root_item, [p_label, "Portal", f"{p_svcs} svcs", ""])
                    p_item.setToolTip(0, f"{p.get('portal_name_en', '')}\n{p.get('portal_name_mr', '')}\nURL: {p.get('official_url', '')}")
                    p_item.setFlags(p_item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
                    p_item.setCheckState(0, Qt.CheckState.Unchecked)
                    p_item.setData(0, Qt.ItemDataRole.UserRole, ("portal", p, {"parent_list": self.data["portals"]}))
                    if select_target_id and p.get("portal_id") == select_target_id:
                        item_to_select = p_item

                    for d in p.get("departments", []):
                        d_svcs = sum(len(sd.get("services", [])) for sd in d.get("sub_departments", []))
                        d_label = self._format_node_label("🏛", d.get("department_name_en", ""), d.get("department_name_mr", ""))
                        d_item = QTreeWidgetItem(p_item, [d_label, "Dept", f"{d_svcs} svcs", ""])
                        d_item.setToolTip(0, f"{d.get('department_name_en', '')}\n{d.get('department_name_mr', '')}\nID: {d.get('department_id', '')}")
                        d_item.setFlags(d_item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
                        d_item.setCheckState(0, Qt.CheckState.Unchecked)
                        d_item.setData(0, Qt.ItemDataRole.UserRole, ("department", d, {"portal": p, "parent_list": p["departments"]}))
                        if select_target_id and d.get("department_id") == select_target_id:
                            item_to_select = d_item

                        for sd in d.get("sub_departments", []):
                            sd_svcs = len(sd.get("services", []))
                            sd_label = self._format_node_label("📂", sd.get("sub_department_name_en", ""), sd.get("sub_department_name_mr", ""))
                            sd_item = QTreeWidgetItem(d_item, [sd_label, "Sub-Dept", f"{sd_svcs} svcs", ""])
                            sd_item.setToolTip(0, f"{sd.get('sub_department_name_en', '')}\n{sd.get('sub_department_name_mr', '')}\nID: {sd.get('sub_department_id', '')}")
                            sd_item.setFlags(sd_item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
                            sd_item.setCheckState(0, Qt.CheckState.Unchecked)
                            sd_item.setData(0, Qt.ItemDataRole.UserRole, ("sub_department", sd, {"portal": p, "dept": d, "parent_list": d["sub_departments"]}))
                            if select_target_id and sd.get("sub_department_id") == select_target_id:
                                item_to_select = sd_item

                            for s in sd.get("services", []):
                                sid = s.get("service_id", "")
                                fee = float(s.get("govt_fee_inr", 0) or 0)
                                fee_txt = "Free" if fee == 0 else f"₹{fee:g}"
                                yt_cnt = len(s.get("reference_links", {}).get("youtube", [])) if isinstance(s.get("reference_links"), dict) else 0
                                yt_txt = f"🎬 {yt_cnt}" if yt_cnt else "—"

                                s_label = self._format_node_label("📄", s.get("service_name_en", ""), s.get("service_name_mr", ""))
                                s_item = QTreeWidgetItem(sd_item, [s_label, "Service", fee_txt, yt_txt])
                                s_item.setToolTip(
                                    0,
                                    f"{s.get('service_name_en', '')}\n{s.get('service_name_mr', '')}\n"
                                    f"ID: {sid}  |  Fee: {fee_txt}  |  RTS: {s.get('rts_time_limit_days', '—')} days",
                                )
                                s_item.setFlags(s_item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                                s_item.setCheckState(0, Qt.CheckState.Checked if sid in prev_checked else Qt.CheckState.Unchecked)
                                s_item.setData(0, Qt.ItemDataRole.UserRole, ("service", s, {"portal": p, "dept": d, "subdept": sd, "parent_list": sd["services"]}))
                                if yt_cnt:
                                    s_item.setForeground(3, QColor("#DC2626"))
                                self._service_item_lookup[sid] = s_item
                                if select_target_id and sid == select_target_id:
                                    item_to_select = s_item

                root_item.setExpanded(True)

            self.tree.setCurrentItem(item_to_select)
            self.apply_tree_filters()
            self._update_status_counts()

        def tree_set_word_wrap(self, enabled: bool) -> None:
            self.tree.setWordWrap(enabled)
            self.tree.setTextElideMode(Qt.TextElideMode.ElideNone if enabled else Qt.TextElideMode.ElideRight)
            self.tree.scheduleDelayedItemsLayout()

        def tree_autofit_columns(self) -> None:
            for c in range(self.tree.columnCount()):
                self.tree.resizeColumnToContents(c)
            # Add a tiny padding buffer so text doesn't touch the divider
            for c in range(self.tree.columnCount()):
                self.tree.setColumnWidth(c, self.tree.columnWidth(c) + 16)

        def tree_reset_columns(self) -> None:
            configure_interactive_header(self.tree.header(), [370, 74, 80, 52], stretch_last=False, min_width=40)

        def tree_expand_all(self) -> None:
            self.tree.expandAll()

        def tree_collapse_all(self) -> None:
            self.tree.collapseAll()
            if self.tree.topLevelItemCount():
                self.tree.topLevelItem(0).setExpanded(True)

        def tree_expand_to_depth(self, depth: int) -> None:
            self.tree.collapseAll()
            self.tree.expandToDepth(depth)

        def tree_check_all(self, state: Qt.CheckState) -> None:
            if not self.tree.topLevelItemCount():
                return
            root = self.tree.topLevelItem(0)
            for i in range(root.childCount()):
                p_item = root.child(i)
                if not p_item.isHidden():
                    p_item.setCheckState(0, state)
            self._update_status_counts()

        def _on_tree_item_check_changed(self, item: QTreeWidgetItem, col: int) -> None:
            if col == 0:
                self._update_status_counts()

        def get_checked_ids(self) -> Tuple[Set[str], Set[str], Set[str], Set[str]]:
            svc_ids, p_ids, d_ids, sd_ids = set(), set(), set(), set()

            def walk(item: QTreeWidgetItem):
                ctx = item.data(0, Qt.ItemDataRole.UserRole)
                if ctx:
                    kind, obj, _ = ctx
                    if item.checkState(0) == Qt.CheckState.Checked:
                        if kind == "service":
                            svc_ids.add(obj.get("service_id", ""))
                        elif kind == "portal":
                            p_ids.add(obj.get("portal_id", ""))
                        elif kind == "department":
                            d_ids.add(obj.get("department_id", ""))
                        elif kind == "sub_department":
                            sd_ids.add(obj.get("sub_department_id", ""))
                for i in range(item.childCount()):
                    walk(item.child(i))

            for i in range(self.tree.topLevelItemCount()):
                walk(self.tree.topLevelItem(i))
            return svc_ids, p_ids, d_ids, sd_ids

        def _update_status_counts(self) -> None:
            total_svcs = len(TreeDataEngine.collect_all_services_flat(self.data))
            total_portals = len(self.data.get("portals", []))
            checked_svcs = len(self.get_checked_ids()[0])
            self.sb_counts.setText(f"Portals: {total_portals}  |  Services: {total_svcs}  |  ")
            self.sb_checked.setText(f"Checked: {checked_svcs}")

        def apply_tree_filters(self) -> None:
            query = self.search_input.text().strip().lower()
            mode = self.filter_combo.currentIndex()
            if not self.tree.topLevelItemCount():
                return
            root = self.tree.topLevelItem(0)
            matched_services = 0

            def matches_service(s: Dict[str, Any], s_item: QTreeWidgetItem) -> bool:
                vids = s.get("reference_links", {}).get("youtube", []) if isinstance(s.get("reference_links"), dict) else []
                fee = float(s.get("govt_fee_inr", 0) or 0)
                if mode == 1 and not vids:
                    return False
                if mode == 2 and vids:
                    return False
                if mode == 3 and fee != 0:
                    return False
                if mode == 4 and fee <= 0:
                    return False
                if mode == 5 and not s.get("prerequisite_services"):
                    return False
                if mode == 6 and s_item.checkState(0) != Qt.CheckState.Checked:
                    return False
                if not query:
                    return True
                haystack = " ".join([
                    str(s.get("service_id", "")),
                    str(s.get("service_name_en", "")),
                    str(s.get("service_name_mr", "")),
                    str(s.get("designated_officer", "")),
                    str(s.get("official_direct_url", "")),
                    " ".join(doc for dg in s.get("doc_list", []) for doc in dg.get("documents", [])),
                ]).lower()
                return query in haystack

            def filter_node(item: QTreeWidgetItem) -> bool:
                nonlocal matched_services
                ctx = item.data(0, Qt.ItemDataRole.UserRole)
                if not ctx:
                    return True
                kind, obj, _ = ctx
                if kind == "service":
                    vis = matches_service(obj, item)
                    item.setHidden(not vis)
                    if vis:
                        matched_services += 1
                    return vis

                any_child_vis = False
                for i in range(item.childCount()):
                    if filter_node(item.child(i)):
                        any_child_vis = True

                self_match = False
                if mode == 0 and query and kind in ("portal", "department", "sub_department"):
                    blob = " ".join(str(v) for _, v in obj.items() if isinstance(v, str)).lower()
                    self_match = query in blob

                vis = any_child_vis or self_match or (mode == 0 and not query)
                if kind != "root":
                    item.setHidden(not vis)
                if (query or mode != 0) and any_child_vis:
                    item.setExpanded(True)
                return vis

            filter_node(root)
            if query or mode != 0:
                self.match_count_lbl.setText(f"{matched_services} hit(s)")
            else:
                self.match_count_lbl.setText("")

        # ---------------------------------------------------------------------
        # TREE CONTEXT MENU & CRUD (INCLUDING REPARENTING & BULK EDIT)
        # ---------------------------------------------------------------------
        def _show_tree_context_menu(self, pos) -> None:
            item = self.tree.itemAt(pos)
            if item:
                self.tree.setCurrentItem(item)
            menu = QMenu(self)
            menu.addAction("+ Add Portal", self.crud_add_portal)
            menu.addAction("+ Add Child to Selected", self.crud_add_child)
            menu.addAction("Duplicate Selected", self.crud_duplicate_selected)
            menu.addAction("Move / Reparent Selected...", self.crud_move_node_parent)
            menu.addSeparator()
            menu.addAction("📋 Copy WhatsApp Checklist", self.action_copy_whatsapp_checklist)
            menu.addSeparator()
            menu.addAction("Move Up ↑", lambda: self.crud_move_sibling(-1))
            menu.addAction("Move Down ↓", lambda: self.crud_move_sibling(1))
            menu.addSeparator()
            menu.addAction("Expand Selected Branch", lambda: self._expand_branch(item, True))
            menu.addAction("Collapse Selected Branch", lambda: self._expand_branch(item, False))
            menu.addAction("↔ Auto-Fit All Columns", self.tree_autofit_columns)
            menu.addSeparator()
            menu.addAction("Delete Selected", self.crud_delete_selected)
            menu.exec(self.tree.viewport().mapToGlobal(pos))

        def _expand_branch(self, item: Optional[QTreeWidgetItem], expand: bool) -> None:
            if not item:
                return
            item.setExpanded(expand)
            for i in range(item.childCount()):
                self._expand_branch(item.child(i), expand)

        def crud_add_portal(self) -> None:
            name, ok = QInputDialog.getText(self, "Add Portal", "Portal Name (English):")
            if not ok or not name.strip():
                return
            self._push_undo_snapshot()
            ids = TreeDataEngine.collect_all_ids(self.data)["portal"]
            new_p = TreeDataEngine.new_portal_template(ids, name.strip())
            self.data.setdefault("portals", []).append(new_p)
            self.rebuild_tree(select_target_id=new_p["portal_id"])
            self.refresh_analytics()

        def crud_add_child(self) -> None:
            if not self.current_node_ctx:
                self.crud_add_portal()
                return
            kind, obj, _ = self.current_node_ctx
            if kind == "root":
                self.crud_add_portal()
                return
            if kind == "service":
                QMessageBox.information(self, "Add Child", "A Service is a leaf node. Select a Sub-Department to add another Service.")
                return

            label_map = {
                "portal": ("Department", "department", "departments", TreeDataEngine.new_department_template, "department_id"),
                "department": ("Sub-Department", "sub_department", "sub_departments", TreeDataEngine.new_sub_department_template, "sub_department_id"),
                "sub_department": ("Service", "service", "services", TreeDataEngine.new_service_template, "service_id"),
            }
            title, id_bucket, list_key, factory, id_key = label_map[kind]
            name, ok = QInputDialog.getText(self, f"Add {title}", f"{title} Name (English):")
            if not ok or not name.strip():
                return

            self._push_undo_snapshot()
            existing = TreeDataEngine.collect_all_ids(self.data)[id_bucket]
            new_obj = factory(existing, name.strip())
            obj.setdefault(list_key, []).append(new_obj)
            self.rebuild_tree(select_target_id=new_obj[id_key])
            self.refresh_analytics()

        def crud_duplicate_selected(self) -> None:
            if not self.current_node_ctx or self.current_node_ctx[0] == "root":
                return
            kind, obj, meta = self.current_node_ctx
            parent_list = meta.get("parent_list")
            if not isinstance(parent_list, list):
                return

            self._push_undo_snapshot()
            cloned = copy.deepcopy(obj)
            all_ids = TreeDataEngine.collect_all_ids(self.data)
            id_key_map = {
                "portal": ("portal_id", "portal_name_en", "portal"),
                "department": ("department_id", "department_name_en", "department"),
                "sub_department": ("sub_department_id", "sub_department_name_en", "sub_department"),
                "service": ("service_id", "service_name_en", "service"),
            }
            id_k, name_k, bucket = id_key_map[kind]
            cloned[id_k] = TreeDataEngine.slugify_id("", f"{cloned.get(id_k, kind)}_copy", all_ids[bucket])
            cloned[name_k] = f"{cloned.get(name_k, '')} (Copy)"

            def uniquify_nested(node_kind: str, node: Dict[str, Any]):
                if node_kind == "portal":
                    for d in node.get("departments", []):
                        d["department_id"] = TreeDataEngine.slugify_id("", f"{d.get('department_id', 'd')}_copy", all_ids["department"])
                        all_ids["department"].add(d["department_id"])
                        uniquify_nested("department", d)
                elif node_kind == "department":
                    for sd in node.get("sub_departments", []):
                        sd["sub_department_id"] = TreeDataEngine.slugify_id("", f"{sd.get('sub_department_id', 'sd')}_copy", all_ids["sub_department"])
                        all_ids["sub_department"].add(sd["sub_department_id"])
                        uniquify_nested("sub_department", sd)
                elif node_kind == "sub_department":
                    for s in node.get("services", []):
                        s["service_id"] = TreeDataEngine.slugify_id("", f"{s.get('service_id', 's')}_copy", all_ids["service"])
                        all_ids["service"].add(s["service_id"])

            uniquify_nested(kind, cloned)
            idx = parent_list.index(obj)
            parent_list.insert(idx + 1, cloned)
            self.rebuild_tree(select_target_id=cloned[id_k])
            self.refresh_analytics()

        def crud_move_node_parent(self) -> None:
            if not self.current_node_ctx or self.current_node_ctx[0] in ("root", "portal"):
                QMessageBox.information(self, "Move Node", "Select a Department, Sub-Department, or Service to move to another parent.")
                return
            kind, obj, meta = self.current_node_ctx
            src_list = meta.get("parent_list")
            if not isinstance(src_list, list):
                return

            targets: List[Tuple[str, Dict[str, Any]]] = []
            dest_key = ""
            if kind == "department":
                dest_key = "departments"
                for p in self.data.get("portals", []):
                    if p.get("departments") is not src_list:
                        targets.append((f"🌐 {p.get('portal_name_en', '')}", p))
            elif kind == "sub_department":
                dest_key = "sub_departments"
                for p in self.data.get("portals", []):
                    for d in p.get("departments", []):
                        if d.get("sub_departments") is not src_list:
                            targets.append((f"{p.get('portal_name_en', '')}  ›  {d.get('department_name_en', '')}", d))
            elif kind == "service":
                dest_key = "services"
                for p in self.data.get("portals", []):
                    for d in p.get("departments", []):
                        for sd in d.get("sub_departments", []):
                            if sd.get("services") is not src_list:
                                targets.append((
                                    f"{p.get('portal_name_en', '')}  ›  {d.get('department_name_en', '')}  ›  {sd.get('sub_department_name_en', '')}",
                                    sd,
                                ))

            if not targets:
                QMessageBox.information(self, "Move Node", "No other valid destination parent exists.")
                return

            dlg = MoveNodeDialog(kind, targets, parent=self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            dest_parent = dlg.get_selected_target()
            if not dest_parent:
                return

            self._push_undo_snapshot()
            src_list.remove(obj)
            dest_parent.setdefault(dest_key, []).append(obj)
            id_k = {"department": "department_id", "sub_department": "sub_department_id", "service": "service_id"}[kind]
            self.rebuild_tree(select_target_id=obj.get(id_k))
            self.refresh_analytics()
            self.statusBar().showMessage("Moved node to new parent.", 3500)

        def crud_move_sibling(self, delta: int) -> None:
            if not self.current_node_ctx or self.current_node_ctx[0] == "root":
                return
            kind, obj, meta = self.current_node_ctx
            parent_list = meta.get("parent_list")
            if not isinstance(parent_list, list):
                return
            idx = parent_list.index(obj)
            target = idx + delta
            if target < 0 or target >= len(parent_list):
                return
            self._push_undo_snapshot()
            parent_list[idx], parent_list[target] = parent_list[target], parent_list[idx]
            id_key = {"portal": "portal_id", "department": "department_id", "sub_department": "sub_department_id", "service": "service_id"}[kind]
            self.rebuild_tree(select_target_id=obj.get(id_key))

        def crud_delete_selected(self) -> None:
            if not self.current_node_ctx or self.current_node_ctx[0] == "root":
                return
            kind, obj, meta = self.current_node_ctx
            parent_list = meta.get("parent_list")
            if not isinstance(parent_list, list):
                return
            name = (
                obj.get("service_name_en")
                or obj.get("sub_department_name_en")
                or obj.get("department_name_en")
                or obj.get("portal_name_en")
                or "Selected item"
            )
            resp = QMessageBox.question(
                self,
                "Confirm Delete",
                f"Delete this {kind.replace('_', ' ').title()} and all its children?\n\n{name}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if resp != QMessageBox.StandardButton.Yes:
                return
            self._push_undo_snapshot()
            parent_list.remove(obj)
            self._clear_editor_dirty()
            self.rebuild_tree()
            self.refresh_analytics()

        def action_bulk_edit_checked(self) -> None:
            svc_ids = self.get_checked_ids()[0]
            if not svc_ids:
                QMessageBox.information(self, "Bulk Edit", "Check one or more services in the left tree first.")
                return
            dlg = BulkEditDialog(len(svc_ids), parent=self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            updates = dlg.get_updates()
            if all(v is None for v in updates.values()):
                return
            self._push_undo_snapshot()
            cnt = TreeDataEngine.bulk_update_services(self.data, svc_ids, **updates)
            self.rebuild_tree()
            self.refresh_analytics()
            QMessageBox.information(self, "Bulk Edit Complete", f"Updated {cnt} checked service(s).")

        def action_copy_whatsapp_checklist(self) -> None:
            if not self.current_node_ctx or self.current_node_ctx[0] != "service":
                QMessageBox.information(self, "Select Service", "Please select a Service node in the tree to copy its WhatsApp checklist.")
                return
            _, svc, meta = self.current_node_ctx
            txt = TreeDataEngine.format_whatsapp_checklist(svc, meta.get("portal"))
            QApplication.clipboard().setText(txt)
            self.statusBar().showMessage("📋 Bilingual WhatsApp checklist copied to clipboard!", 4000)

        # ---------------------------------------------------------------------
        # VISUAL EDITOR LOAD & SAVE (WITH UNSAVED GUARD)
        # ---------------------------------------------------------------------
        def _on_tree_selection_changed(self, current: Optional[QTreeWidgetItem], previous: Optional[QTreeWidgetItem]) -> None:
            if self._editor_dirty and previous is not None and current is not previous:
                resp = QMessageBox.question(
                    self,
                    "Unapplied Node Changes",
                    "You edited fields on the previous node without clicking 'Apply Node Changes'.\nApply them before switching?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
                )
                if resp == QMessageBox.StandardButton.Cancel:
                    with QSignalBlocker(self.tree):
                        self.tree.setCurrentItem(previous)
                    return
                if resp == QMessageBox.StandardButton.Yes:
                    self.apply_current_editor_changes(rebuild=False)
                else:
                    self._clear_editor_dirty()

            if not current:
                self.current_node_ctx = None
                self.editor_stack.setCurrentIndex(0)
                return
            self.current_node_ctx = current.data(0, Qt.ItemDataRole.UserRole)
            self.reload_current_editor()
            self.refresh_preview_tab()
            self.refresh_raw_json_view()

        def reload_current_editor(self) -> None:
            if not self.current_node_ctx:
                self.editor_stack.setCurrentIndex(0)
                self._clear_editor_dirty()
                return
            self._loading_editor = True
            try:
                kind, obj, _ = self.current_node_ctx
                if kind == "root":
                    self.editor_title_lbl.setText("📁 Root Document Metadata")
                    self.root_schema_edit.setText(str(obj.get("schema_version", "")))
                    self.root_region_edit.setText(str(obj.get("region", "")))
                    self.root_updated_edit.setText(str(obj.get("last_updated", "")))
                    vcp = obj.get("video_curation_policy", {})
                    self.root_min_views_spin.setValue(int(vcp.get("minimum_views_threshold", 50000) if isinstance(vcp, dict) else 50000))
                    self.root_specs_edit.setPlainText(json.dumps(obj.get("global_technical_upload_specs", {}), ensure_ascii=False, indent=2))
                    self.editor_stack.setCurrentIndex(1)

                elif kind == "portal":
                    self.editor_title_lbl.setText(f"🌐 Portal: {obj.get('portal_name_en', '')}")
                    self.p_id_edit.setText(obj.get("portal_id", ""))
                    self.p_en_edit.setText(obj.get("portal_name_en", ""))
                    self.p_mr_edit.setText(obj.get("portal_name_mr", ""))
                    self.p_url_edit.setText(obj.get("official_url", ""))
                    self.p_level_edit.setText(obj.get("level", ""))
                    self.p_helpline_edit.setText(obj.get("helpline", ""))
                    self.p_update_edit.setPlainText(obj.get("critical_2026_update", ""))
                    self.p_auth_list.set_items(obj.get("auth_modes", []))
                    self.p_appeal_list.set_items(obj.get("appeal_hierarchy_rts", []))
                    self.editor_stack.setCurrentIndex(2)

                elif kind == "department":
                    self.editor_title_lbl.setText(f"🏛 Department: {obj.get('department_name_en', '')}")
                    self.d_id_edit.setText(obj.get("department_id", ""))
                    self.d_en_edit.setText(obj.get("department_name_en", ""))
                    self.d_mr_edit.setText(obj.get("department_name_mr", ""))
                    self.editor_stack.setCurrentIndex(3)

                elif kind == "sub_department":
                    self.editor_title_lbl.setText(f"📂 Sub-Department: {obj.get('sub_department_name_en', '')}")
                    self.sd_id_edit.setText(obj.get("sub_department_id", ""))
                    self.sd_en_edit.setText(obj.get("sub_department_name_en", ""))
                    self.sd_mr_edit.setText(obj.get("sub_department_name_mr", ""))
                    self.editor_stack.setCurrentIndex(4)

                elif kind == "service":
                    self.editor_title_lbl.setText(f"📄 Service: {obj.get('service_name_en', '')}")
                    self.s_id_edit.setText(obj.get("service_id", ""))
                    self.s_en_edit.setText(obj.get("service_name_en", ""))
                    self.s_mr_edit.setText(obj.get("service_name_mr", ""))
                    self.s_url_edit.setText(obj.get("official_direct_url", ""))
                    self.s_rts_spin.setValue(int(obj.get("rts_time_limit_days", 0) or 0))
                    self.s_fee_spin.setValue(float(obj.get("govt_fee_inr", 0.0) or 0.0))
                    self.s_officer_edit.setText(obj.get("designated_officer", ""))
                    self.s_validity_edit.setText(obj.get("validity", ""))
                    self.s_prereq_edit.setText(", ".join(obj.get("prerequisite_services", [])))

                    self._editing_doc_groups = copy.deepcopy(obj.get("doc_list", []))
                    self._refresh_doc_groups_table()

                    self.s_steps_editor.set_items(obj.get("navigation_tree_steps", []))
                    self.s_reject_editor.set_items(obj.get("common_rejection_reasons", []))
                    self.s_tips_editor.set_items(obj.get("pro_tips", []))

                    vids = obj.get("reference_links", {}).get("youtube", []) if isinstance(obj.get("reference_links"), dict) else []
                    self._editing_yt_videos = copy.deepcopy(vids)
                    self._refresh_yt_table()
                    self.editor_stack.setCurrentIndex(5)
            finally:
                self._loading_editor = False
                self._clear_editor_dirty()

        def apply_current_editor_changes(self, rebuild: bool = True) -> None:
            if not self.current_node_ctx:
                return
            kind, obj, _ = self.current_node_ctx

            if kind == "root":
                try:
                    specs = json.loads(self.root_specs_edit.toPlainText() or "{}")
                except Exception as exc:
                    QMessageBox.warning(self, "Invalid JSON", f"Global Upload Specs JSON is invalid:\n{exc}")
                    return
                self._push_undo_snapshot()
                obj["schema_version"] = self.root_schema_edit.text().strip()
                obj["region"] = self.root_region_edit.text().strip()
                obj["last_updated"] = self.root_updated_edit.text().strip()
                obj.setdefault("video_curation_policy", {})["minimum_views_threshold"] = self.root_min_views_spin.value()
                obj["global_technical_upload_specs"] = specs
                target_id = None

            elif kind == "portal":
                if not self.p_id_edit.text().strip() or not self.p_en_edit.text().strip():
                    QMessageBox.warning(self, "Validation", "Portal ID and Portal Name (EN) are required.")
                    return
                self._push_undo_snapshot()
                obj["portal_id"] = self.p_id_edit.text().strip()
                obj["portal_name_en"] = self.p_en_edit.text().strip()
                obj["portal_name_mr"] = self.p_mr_edit.text().strip()
                obj["official_url"] = self.p_url_edit.text().strip()
                obj["level"] = self.p_level_edit.text().strip()
                obj["helpline"] = self.p_helpline_edit.text().strip()
                upd = self.p_update_edit.toPlainText().strip()
                if upd:
                    obj["critical_2026_update"] = upd
                elif "critical_2026_update" in obj:
                    del obj["critical_2026_update"]
                auths = self.p_auth_list.get_items()
                if auths:
                    obj["auth_modes"] = auths
                appeals = self.p_appeal_list.get_items()
                if appeals:
                    obj["appeal_hierarchy_rts"] = appeals
                target_id = obj["portal_id"]

            elif kind == "department":
                if not self.d_id_edit.text().strip() or not self.d_en_edit.text().strip():
                    QMessageBox.warning(self, "Validation", "Department ID and Name (EN) are required.")
                    return
                self._push_undo_snapshot()
                obj["department_id"] = self.d_id_edit.text().strip()
                obj["department_name_en"] = self.d_en_edit.text().strip()
                obj["department_name_mr"] = self.d_mr_edit.text().strip()
                target_id = obj["department_id"]

            elif kind == "sub_department":
                if not self.sd_id_edit.text().strip() or not self.sd_en_edit.text().strip():
                    QMessageBox.warning(self, "Validation", "Sub-Department ID and Name (EN) are required.")
                    return
                self._push_undo_snapshot()
                obj["sub_department_id"] = self.sd_id_edit.text().strip()
                obj["sub_department_name_en"] = self.sd_en_edit.text().strip()
                obj["sub_department_name_mr"] = self.sd_mr_edit.text().strip()
                target_id = obj["sub_department_id"]

            elif kind == "service":
                if not self.s_id_edit.text().strip() or not self.s_en_edit.text().strip():
                    QMessageBox.warning(self, "Validation", "Service ID and Service Name (EN) are required.")
                    return
                self._push_undo_snapshot()
                obj["service_id"] = self.s_id_edit.text().strip()
                obj["service_name_en"] = self.s_en_edit.text().strip()
                obj["service_name_mr"] = self.s_mr_edit.text().strip()
                direct_u = self.s_url_edit.text().strip()
                if direct_u:
                    obj["official_direct_url"] = direct_u
                elif "official_direct_url" in obj:
                    del obj["official_direct_url"]
                obj["rts_time_limit_days"] = self.s_rts_spin.value()
                obj["govt_fee_inr"] = round(self.s_fee_spin.value(), 2)
                obj["designated_officer"] = self.s_officer_edit.text().strip()
                if self.s_validity_edit.text().strip():
                    obj["validity"] = self.s_validity_edit.text().strip()
                obj["prerequisite_services"] = [x.strip() for x in self.s_prereq_edit.text().split(",") if x.strip()]
                obj["doc_list"] = copy.deepcopy(self._editing_doc_groups)
                obj["navigation_tree_steps"] = self.s_steps_editor.get_items()
                obj["reference_links"] = {"youtube": copy.deepcopy(self._editing_yt_videos)}
                rejs = self.s_reject_editor.get_items()
                if rejs:
                    obj["common_rejection_reasons"] = rejs
                elif "common_rejection_reasons" in obj:
                    del obj["common_rejection_reasons"]
                tips = self.s_tips_editor.get_items()
                if tips:
                    obj["pro_tips"] = tips
                elif "pro_tips" in obj:
                    del obj["pro_tips"]
                target_id = obj["service_id"]
            else:
                return

            self._clear_editor_dirty()
            if rebuild:
                self.rebuild_tree(select_target_id=target_id)
                self.refresh_preview_tab()
                self.refresh_analytics()
                self.refresh_raw_json_view()
            self.statusBar().showMessage("✓ Changes applied to node (Press Ctrl+S to save to disk).", 4000)

        # --- Sub-Editors ---
        def _refresh_doc_groups_table(self) -> None:
            self.doc_groups_table.setRowCount(len(self._editing_doc_groups))
            for r, dg in enumerate(self._editing_doc_groups):
                label = dg.get("group_name_en", "")
                if dg.get("group_name_mr"):
                    label += f" ({dg['group_name_mr']})"
                self.doc_groups_table.setItem(r, 0, QTableWidgetItem(label))
                self.doc_groups_table.setItem(r, 1, QTableWidgetItem(dg.get("rule", "")))
                self.doc_groups_table.setItem(r, 2, QTableWidgetItem(dg.get("rule_display", "")))
                self.doc_groups_table.setItem(r, 3, QTableWidgetItem(str(len(dg.get("documents", [])))))

        def _add_doc_group(self) -> None:
            dlg = DocGroupDialog(parent=self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self._editing_doc_groups.append(dlg.get_result())
                self._refresh_doc_groups_table()
                self._mark_editor_dirty()

        def _edit_doc_group(self) -> None:
            row = self.doc_groups_table.currentRow()
            if row < 0 or row >= len(self._editing_doc_groups):
                return
            dlg = DocGroupDialog(self._editing_doc_groups[row], parent=self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self._editing_doc_groups[row] = dlg.get_result()
                self._refresh_doc_groups_table()
                self._mark_editor_dirty()

        def _delete_doc_group(self) -> None:
            row = self.doc_groups_table.currentRow()
            if 0 <= row < len(self._editing_doc_groups):
                self._editing_doc_groups.pop(row)
                self._refresh_doc_groups_table()
                self._mark_editor_dirty()

        def _move_doc_group(self, delta: int) -> None:
            row = self.doc_groups_table.currentRow()
            target = row + delta
            if row < 0 or target < 0 or target >= len(self._editing_doc_groups):
                return
            self._editing_doc_groups[row], self._editing_doc_groups[target] = (
                self._editing_doc_groups[target],
                self._editing_doc_groups[row],
            )
            self._refresh_doc_groups_table()
            self.doc_groups_table.selectRow(target)
            self._mark_editor_dirty()

        def _refresh_yt_table(self) -> None:
            self.yt_table.setRowCount(len(self._editing_yt_videos))
            for r, v in enumerate(self._editing_yt_videos):
                self.yt_table.setItem(r, 0, QTableWidgetItem(v.get("channel", "")))
                self.yt_table.setItem(r, 1, QTableWidgetItem(v.get("title", "")))
                self.yt_table.setItem(r, 2, QTableWidgetItem(f"{int(v.get('views_verified', 0) or 0):,}"))
                self.yt_table.setItem(r, 3, QTableWidgetItem(v.get("publish_date", "")))
                self.yt_table.setItem(r, 4, QTableWidgetItem(v.get("url", "")))

        def _add_yt_video(self) -> None:
            min_v = int(self.data.get("video_curation_policy", {}).get("minimum_views_threshold", 50000))
            dlg = YouTubeVideoDialog(min_views=min_v, parent=self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self._editing_yt_videos.append(dlg.get_result())
                self._refresh_yt_table()
                self._mark_editor_dirty()

        def _edit_yt_video(self) -> None:
            row = self.yt_table.currentRow()
            if row < 0 or row >= len(self._editing_yt_videos):
                return
            min_v = int(self.data.get("video_curation_policy", {}).get("minimum_views_threshold", 50000))
            dlg = YouTubeVideoDialog(self._editing_yt_videos[row], min_views=min_v, parent=self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self._editing_yt_videos[row] = dlg.get_result()
                self._refresh_yt_table()
                self._mark_editor_dirty()

        def _delete_yt_video(self) -> None:
            row = self.yt_table.currentRow()
            if 0 <= row < len(self._editing_yt_videos):
                self._editing_yt_videos.pop(row)
                self._refresh_yt_table()
                self._mark_editor_dirty()

        def _open_selected_yt_video(self) -> None:
            row = self.yt_table.currentRow()
            if 0 <= row < len(self._editing_yt_videos):
                url = self._editing_yt_videos[row].get("url", "").strip()
                if url:
                    webbrowser.open(url)

        def _pick_prerequisites(self) -> None:
            all_svcs = [
                (s.get("service_id", ""), s.get("service_name_en", ""))
                for _, _, _, s in TreeDataEngine.collect_all_services_flat(self.data)
            ]
            current_sel = [x.strip() for x in self.s_prereq_edit.text().split(",") if x.strip()]
            dlg = PrerequisitePickerDialog(all_svcs, current_sel, self.s_id_edit.text().strip(), parent=self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.s_prereq_edit.setText(", ".join(dlg.get_selected_ids()))
                self._mark_editor_dirty()

        # ---------------------------------------------------------------------
        # PREVIEW, ANALYTICS & RAW JSON
        # ---------------------------------------------------------------------
        def refresh_preview_tab(self) -> None:
            if not self.current_node_ctx:
                self.preview_browser.setHtml("<p style='color:#64748B;'>Select a node to preview.</p>")
                return
            kind, obj, meta = self.current_node_ctx
            if kind == "service":
                self.preview_browser.setHtml(
                    TreeDataEngine.render_service_html(obj, meta.get("portal"), meta.get("dept"), meta.get("subdept"))
                )
            elif kind == "portal":
                svcs = sum(len(sd.get("services", [])) for d in obj.get("departments", []) for sd in d.get("sub_departments", []))
                e = html.escape
                u = e(obj.get("official_url", ""))
                upd = f"<div style='background:#FEF3C7;border-left:4px solid #D97706;padding:8px 12px;margin:10px 0;color:#0F172A;'><b>2026 Update:</b> {e(obj['critical_2026_update'])}</div>" if obj.get("critical_2026_update") else ""
                self.preview_browser.setHtml(
                    f"<div style='background:#FFFFFF;color:#0F172A;padding:12px;'>"
                    f"<h2 style='color:#1E3A8A;'>{e(obj.get('portal_name_en', ''))}</h2>"
                    f"<h3>{e(obj.get('portal_name_mr', ''))}</h3>"
                    f"<p><b>Official URL:</b> <a href='{u}'>{u}</a><br/>"
                    f"<b>Level:</b> {e(obj.get('level', ''))} &bull; <b>Helpline:</b> {e(obj.get('helpline', '—'))}<br/>"
                    f"<b>Departments:</b> {len(obj.get('departments', []))} &bull; <b>Total Services:</b> {svcs}</p>{upd}</div>"
                )
            else:
                self.preview_browser.setHtml(
                    f"<h3>{html.escape(kind.replace('_', ' ').title())}</h3>"
                    f"<pre style='padding:12px;border-radius:6px;'>{html.escape(json.dumps(obj, ensure_ascii=False, indent=2)[:8000])}</pre>"
                )

        def refresh_analytics(self) -> None:
            report = TreeDataEngine.compute_analytics(self.data)
            k = report["kpis"]
            self.kpi_labels["portals"].setText(str(k["portals"]))
            self.kpi_labels["departments"].setText(str(k["departments"]))
            self.kpi_labels["sub_departments"].setText(str(k["sub_departments"]))
            self.kpi_labels["services"].setText(str(k["services"]))
            self.kpi_labels["doc_groups"].setText(f"{k['doc_groups']} ({k['docs_listed']} docs)")
            self.kpi_labels["yt_coverage"].setText(f"{k['services_with_yt']}/{k['services']} ({k['yt_coverage_pct']}%)")
            self.kpi_labels["free_paid"].setText(f"{k['free_services']} Free / {k['paid_services']} Paid")
            self.kpi_labels["avg_rts"].setText(f"{k['avg_rts_days']}d | ₹{k['avg_fee_inr']}")

            pb = report["portal_breakdown"]
            self.portal_stats_table.setRowCount(len(pb))
            for r, row in enumerate(pb):
                vals = [
                    row["portal_name_en"],
                    str(row["departments"]),
                    str(row["sub_departments"]),
                    str(row["services"]),
                    str(row["doc_groups"]),
                    f"{row['yt_services']}/{row['services']} ({row['yt_coverage_pct']}%)",
                    f"{row['avg_rts_days']} d",
                ]
                for c, val in enumerate(vals):
                    self.portal_stats_table.setItem(r, c, QTableWidgetItem(val))

            rc = report["rule_counts"]
            rc_str = "   |   ".join(f"{rule}: {cnt}" for rule, cnt in sorted(rc.items()))
            self.rule_summary_lbl.setText(f"Document Rule Distribution:   {rc_str or 'None'}")

            issues = report["audit_issues"]
            self.audit_table.setRowCount(len(issues))
            sev_colors = {
                "Critical": QColor("#B91C1C"),
                "High": QColor("#DC2626"),
                "Warning": QColor("#D97706"),
                "Info": QColor("#2563EB"),
            }
            for r, iss in enumerate(issues):
                it_sev = QTableWidgetItem(iss["severity"])
                it_sev.setForeground(sev_colors.get(iss["severity"], QColor("#0F172A")))
                it_sev.setData(Qt.ItemDataRole.UserRole, iss["service_id"])
                self.audit_table.setItem(r, 0, it_sev)
                self.audit_table.setItem(r, 1, QTableWidgetItem(iss["portal"]))
                self.audit_table.setItem(r, 2, QTableWidgetItem(iss["service_name"]))
                self.audit_table.setItem(r, 3, QTableWidgetItem(iss["issue"]))

        def _jump_to_audit_service(self, item: QTableWidgetItem) -> None:
            sid = self.audit_table.item(item.row(), 0).data(Qt.ItemDataRole.UserRole)
            target_item = self._service_item_lookup.get(sid)
            if target_item:
                self.search_input.clear()
                self.filter_combo.setCurrentIndex(0)
                p = target_item.parent()
                while p:
                    p.setExpanded(True)
                    p = p.parent()
                self.tree.setCurrentItem(target_item)
                self.right_tabs.setCurrentIndex(0)

        def refresh_raw_json_view(self) -> None:
            payload = self.data if (self.rb_json_full.isChecked() or not self.current_node_ctx) else self.current_node_ctx[1]
            self.raw_json_edit.setPlainText(json.dumps(payload, ensure_ascii=False, indent=2))

        def _prettify_raw_json(self) -> None:
            try:
                parsed = json.loads(self.raw_json_edit.toPlainText())
                self.raw_json_edit.setPlainText(json.dumps(parsed, ensure_ascii=False, indent=2))
            except Exception as exc:
                QMessageBox.warning(self, "Invalid JSON", str(exc))

        def _validate_raw_json(self) -> None:
            try:
                json.loads(self.raw_json_edit.toPlainText())
                QMessageBox.information(self, "JSON Valid", "✓ Valid JSON syntax.")
            except Exception as exc:
                QMessageBox.warning(self, "Invalid JSON", f"Syntax Error:\n{exc}")

        def _apply_raw_json(self) -> None:
            try:
                parsed = json.loads(self.raw_json_edit.toPlainText())
            except Exception as exc:
                QMessageBox.warning(self, "Invalid JSON", f"Cannot apply invalid JSON:\n{exc}")
                return
            if not isinstance(parsed, dict):
                QMessageBox.warning(self, "Schema Error", "Node JSON must be a JSON object ({...}).")
                return

            if self.rb_json_full.isChecked() or not self.current_node_ctx or self.current_node_ctx[0] == "root":
                if "portals" not in parsed or not isinstance(parsed["portals"], list):
                    QMessageBox.warning(self, "Schema Error", "Full document must contain a 'portals' list.")
                    return
                self._push_undo_snapshot()
                self.data = parsed
                self.rebuild_tree()
            else:
                kind, obj, _ = self.current_node_ctx
                self._push_undo_snapshot()
                obj.clear()
                obj.update(parsed)
                id_k = {"portal": "portal_id", "department": "department_id", "sub_department": "sub_department_id", "service": "service_id"}[kind]
                self.rebuild_tree(select_target_id=obj.get(id_k))

            self.refresh_analytics()
            self.statusBar().showMessage("✓ Raw JSON applied successfully.", 4000)

        # ---------------------------------------------------------------------
        # SELECTIVE & COMPLETE IMPORT / EXPORT
        # ---------------------------------------------------------------------
        def action_selective_export_json(self) -> None:
            svc_ids, p_ids, d_ids, sd_ids = self.get_checked_ids()
            if not (svc_ids or p_ids or d_ids or sd_ids):
                QMessageBox.information(self, "No Nodes Checked", "Check one or more items in the left tree first.")
                return
            subtree = TreeDataEngine.extract_selective_tree(self.data, svc_ids, p_ids, d_ids, sd_ids)
            ts = datetime.now().strftime("%Y%m%d_%H%M")
            default_name = f"maharashtra_services_selective_{len(svc_ids)}svcs_{ts}.json"
            path, _ = QFileDialog.getSaveFileName(self, "Export Selected Subtree JSON", default_name, "JSON Files (*.json)")
            if not path:
                return
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(subtree, f, ensure_ascii=False, indent=2)
                QMessageBox.information(
                    self,
                    "Selective Export Complete",
                    f"Exported {len(svc_ids)} selected service(s) across {len(subtree['portals'])} portal(s) to:\n{path}",
                )
            except Exception as exc:
                QMessageBox.critical(self, "Export Error", str(exc))

        def action_selective_import(self) -> None:
            path, _ = QFileDialog.getOpenFileName(self, "Select JSON File to Import / Merge", "", "JSON Files (*.json)")
            if not path:
                return
            try:
                incoming = TreeDataEngine.load_json(path)
            except Exception as exc:
                QMessageBox.critical(self, "Invalid Import File", str(exc))
                return

            dlg = SelectiveImportDialog(incoming, path, parent=self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            subtree = dlg.get_selected_subtree()
            if not subtree.get("portals"):
                QMessageBox.information(self, "Nothing Selected", "No items were checked for import.")
                return

            mode = dlg.get_conflict_mode()
            self._push_undo_snapshot()
            stats = TreeDataEngine.merge_selective_data(self.data, subtree, conflict_mode=mode)
            self.rebuild_tree()
            self.refresh_analytics()
            QMessageBox.information(
                self,
                "Import Summary",
                f"Selective Merge Complete (Conflict Mode: {mode.upper()})\n\n"
                f"• Portals Added: {stats['portals_added']}\n"
                f"• Departments Added: {stats['depts_added']}\n"
                f"• Sub-Departments Added: {stats['subdepts_added']}\n"
                f"• Services Added: {stats['services_added']}\n"
                f"• Services Overwritten: {stats['services_overwritten']}\n"
                f"• Services Skipped (Duplicate): {stats['services_skipped']}\n"
                f"• Services Auto-Renamed: {stats['services_renamed']}",
            )

        def action_export_csv(self, selective: bool = False) -> None:
            only_ids = None
            if selective:
                only_ids = self.get_checked_ids()[0]
                if not only_ids:
                    QMessageBox.information(self, "No Services Checked", "Check at least one service in the tree first.")
                    return
            default = "maharashtra_services_selected.csv" if selective else "maharashtra_services_complete.csv"
            path, _ = QFileDialog.getSaveFileName(self, "Export CSV (Excel UTF-8)", default, "CSV Files (*.csv)")
            if not path:
                return
            try:
                cnt = TreeDataEngine.export_to_csv(self.data, path, only_service_ids=only_ids)
                QMessageBox.information(self, "CSV Export Complete", f"Exported {cnt} service row(s) to:\n{path}")
            except Exception as exc:
                QMessageBox.critical(self, "CSV Export Error", str(exc))

        def action_export_html(self, selective: bool = False) -> None:
            only_ids = None
            if selective:
                only_ids = self.get_checked_ids()[0]
                if not only_ids:
                    QMessageBox.information(self, "No Services Checked", "Check at least one service in the tree first.")
                    return
            default = "maharashtra_checklist_selected.html" if selective else "maharashtra_checklist_complete.html"
            path, _ = QFileDialog.getSaveFileName(self, "Export Printable HTML Checklist", default, "HTML Files (*.html)")
            if not path:
                return
            try:
                cnt = TreeDataEngine.export_to_html_checklist(self.data, path, only_service_ids=only_ids)
                resp = QMessageBox.question(
                    self,
                    "HTML Checklist Ready",
                    f"Exported {cnt} bilingual service card(s) to:\n{path}\n\nOpen in browser now?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if resp == QMessageBox.StandardButton.Yes:
                    webbrowser.open(Path(path).resolve().as_uri())
            except Exception as exc:
                QMessageBox.critical(self, "HTML Export Error", str(exc))

        def _export_single_service_html(self) -> None:
            if not self.current_node_ctx or self.current_node_ctx[0] != "service":
                QMessageBox.information(self, "Select Service", "Please select a Service node in the tree.")
                return
            sid = self.current_node_ctx[1].get("service_id", "service")
            path, _ = QFileDialog.getSaveFileName(self, "Export Service Card HTML", f"{sid}_checklist.html", "HTML Files (*.html)")
            if not path:
                return
            TreeDataEngine.export_to_html_checklist(
                self.data, path, only_service_ids={sid}, doc_title=self.current_node_ctx[1].get("service_name_en", sid)
            )
            webbrowser.open(Path(path).resolve().as_uri())


def main() -> None:
    if not PYSIDE6_AVAILABLE:
        print("ERROR: PySide6 is not installed. Run:\n    pip install PySide6")
        sys.exit(1)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
