from __future__ import annotations
from collections import Counter
from typing import Any

def flatten_records(document: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for pi, portal in enumerate(document.get("portals", [])):
        ppath = ["portals", pi]
        rows.append(_row("portal", portal, ppath, None, None))
        for di, dept in enumerate(portal.get("departments", [])):
            dpath = ppath + ["departments", di]
            rows.append(_row("department", dept, dpath, portal.get("portal_id"), None))
            for si, sub in enumerate(dept.get("sub_departments", [])):
                spath = dpath + ["sub_departments", si]
                rows.append(_row("sub_department", sub, spath, portal.get("portal_id"), dept.get("department_id")))
                for vi, service in enumerate(sub.get("services", [])):
                    vpath = spath + ["services", vi]
                    rows.append(_row("service", service, vpath, portal.get("portal_id"), dept.get("department_id")))
        # The programme catalogue is embedded in metadata as well as exposed as a portal.
    return rows

def _row(kind: str, obj: dict, path: list, portal_id: str | None, department_id: str | None) -> dict:
    id_key = {"portal":"portal_id","department":"department_id","sub_department":"sub_department_id","service":"service_id"}[kind]
    name_en_key = {"portal":"portal_name_en","department":"department_name_en","sub_department":"sub_department_name_en","service":"service_name_en"}[kind]
    name_mr_key = {"portal":"portal_name_mr","department":"department_name_mr","sub_department":"sub_department_name_mr","service":"service_name_mr"}[kind]
    return {
        "kind": kind, "record_id": str(obj.get(id_key) or ""),
        "name_en": str(obj.get(name_en_key) or ""),
        "name_mr": str(obj.get(name_mr_key) or ""),
        "portal_id": portal_id or (obj.get("portal_id") if kind=="portal" else None),
        "department_id": department_id or (obj.get("department_id") if kind=="department" else None),
        "locator": path, "payload": obj
    }

def audit_document(document: dict[str, Any]) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    if not isinstance(document, dict):
        return {"valid": False, "issues":[{"severity":"critical","message":"Root must be an object."}], "counts":{}}
    if not isinstance(document.get("portals"), list):
        issues.append({"severity":"critical","message":"Root portals must be a list."})
        return {"valid":False,"issues":issues,"counts":{}}
    counts = Counter()
    seen: dict[str, int] = Counter()
    for row in flatten_records(document):
        counts[row["kind"]] += 1
        rid = row["record_id"]
        if not rid:
            issues.append({"severity":"high","message":f"Missing ID for {row['name_en'] or row['kind']}"})
        else:
            seen[f'{row["kind"]}:{rid}'] += 1
        if row["kind"] == "service":
            payload = row["payload"]
            if not payload.get("service_name_mr"):
                issues.append({"severity":"warning","message":f'Missing Marathi name: {rid}'})
            for group in payload.get("doc_list", []):
                docs = group.get("documents", [])
                if group.get("total_options") is not None and group["total_options"] != len(docs):
                    issues.append({"severity":"warning","message":f'Document count mismatch: {rid}/{group.get("group_name_en","")}'})
                if group.get("rule") not in {"MANDATORY_ALL","ANY_ONE_OF","ANY_TWO_OF","CONDITIONAL"}:
                    issues.append({"severity":"warning","message":f'Unknown document rule: {rid}'})
    for key, count in seen.items():
        if count > 1:
            issues.append({"severity":"critical","message":f"Duplicate ID {key} ({count} occurrences)"})
    return {"valid":not any(i["severity"]=="critical" for i in issues),"issues":issues,"counts":dict(counts)}
