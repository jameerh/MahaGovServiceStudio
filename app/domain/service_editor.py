from __future__ import annotations

from copy import deepcopy
from typing import Any
from urllib.parse import urlparse


def extract_structured_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Extract structured editor fields from a master-JSON service payload."""
    eligibility = payload.get("eligibility") if isinstance(payload.get("eligibility"), dict) else {}
    benefits = payload.get("benefits") if isinstance(payload.get("benefits"), dict) else {}
    application = payload.get("application") if isinstance(payload.get("application"), dict) else {}
    req_docs = application.get("required_documents", payload.get("required_documents", []))
    if isinstance(req_docs, list):
        req_docs_text = "\n".join(str(x) for x in req_docs)
    else:
        req_docs_text = str(req_docs or "")

    return {
        "service_id": str(payload.get("service_id", "")),
        "service_name_en": str(payload.get("service_name_en", payload.get("name_en", ""))),
        "service_name_mr": str(payload.get("service_name_mr", payload.get("name_mr", ""))),
        "description_en": str(payload.get("description_en", "")),
        "description_mr": str(payload.get("description_mr", "")),
        "category": str(payload.get("category", "")),
        "beneficiary_type": str(eligibility.get("beneficiary_type", payload.get("beneficiary_type", ""))),
        "eligibility_conditions": str(eligibility.get("conditions", payload.get("eligibility_conditions", ""))),
        "financial_assistance": str(benefits.get("financial_assistance", payload.get("financial_assistance", ""))),
        "required_documents": req_docs_text,
        "application_procedure": str(application.get("procedure", payload.get("application_procedure", ""))),
        "official_url": str(application.get("official_url", payload.get("official_url", payload.get("url", "")))),
    }


def validate_structured_fields(fields: dict[str, Any]) -> list[str]:
    """Validate structured service fields; returns a list of error messages."""
    errors: list[str] = []
    if not str(fields.get("service_id", "")).strip():
        errors.append("service_id is required.")
    if not str(fields.get("service_name_en", "")).strip():
        errors.append("English service name is required.")
    url = str(fields.get("official_url", "")).strip()
    if url:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            errors.append("Official URL must be a valid http:// or https:// URL.")
    return errors


def merge_structured_fields(original_payload: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any]:
    """Merge edited structured fields back into original_payload without discarding unknown fields."""
    errors = validate_structured_fields(fields)
    if errors:
        raise ValueError("; ".join(errors))

    merged = deepcopy(original_payload)
    merged["service_id"] = str(fields["service_id"]).strip()
    merged["service_name_en"] = str(fields["service_name_en"]).strip()
    if str(fields.get("service_name_mr", "")).strip():
        merged["service_name_mr"] = str(fields["service_name_mr"]).strip()
    if str(fields.get("description_en", "")).strip():
        merged["description_en"] = str(fields["description_en"]).strip()
    if str(fields.get("description_mr", "")).strip():
        merged["description_mr"] = str(fields["description_mr"]).strip()
    if str(fields.get("category", "")).strip():
        merged["category"] = str(fields["category"]).strip()

    eligibility = deepcopy(merged.get("eligibility")) if isinstance(merged.get("eligibility"), dict) else {}
    if str(fields.get("beneficiary_type", "")).strip():
        eligibility["beneficiary_type"] = str(fields["beneficiary_type"]).strip()
    if str(fields.get("eligibility_conditions", "")).strip():
        eligibility["conditions"] = str(fields["eligibility_conditions"]).strip()
    if eligibility:
        merged["eligibility"] = eligibility

    benefits = deepcopy(merged.get("benefits")) if isinstance(merged.get("benefits"), dict) else {}
    if str(fields.get("financial_assistance", "")).strip():
        benefits["financial_assistance"] = str(fields["financial_assistance"]).strip()
    if benefits:
        merged["benefits"] = benefits

    application = deepcopy(merged.get("application")) if isinstance(merged.get("application"), dict) else {}
    docs_raw = str(fields.get("required_documents", "")).strip()
    if docs_raw:
        application["required_documents"] = [line.strip() for line in docs_raw.splitlines() if line.strip()]
    if str(fields.get("application_procedure", "")).strip():
        application["procedure"] = str(fields["application_procedure"]).strip()
    if str(fields.get("official_url", "")).strip():
        application["official_url"] = str(fields["official_url"]).strip()
    if application:
        merged["application"] = application

    return merged
