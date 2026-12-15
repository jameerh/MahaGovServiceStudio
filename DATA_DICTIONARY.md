# Data dictionary and quality rules

## Current source format

The supplied master JSON uses schema version `6.0.0`. The current app preserves the full root object and all unknown fields. Indexed hierarchy is:

`portals[] → departments[] → sub_departments[] → services[]`

The 11th portal contains the departmental programme catalogue. Other root-level metadata includes document templates, profile UX metadata, centre compliance, bilingual templates, objection playbooks, LGD directory and programme catalogue metadata.

## Current imported dataset

- 11 portals
- 47 departments
- 53 sub-departments
- 265 service/programme records
- 376 indexed hierarchy records in total

These are structural counts from the uploaded JSON, not a claim of government-wide completeness.

## Key quality rules

- IDs must be stable and unique within record type.
- English and Marathi names should be reviewed independently.
- Every official claim should have claim-level evidence.
- `null` means unknown; do not convert unknown fees or benefits to zero.
- Use explicit status semantics: `OFFICIAL_LISTED`, `VERIFY_LIVE`, `HISTORICAL_STATUS_VERIFY`, `PROJECT_STATUS_VERIFY`, etc.
- A programme listing does not prove that applications are open.
- Keep central, state, district and local programme origins distinct.
- Distinguish citizen service, direct benefit, subsidy, institutional grant, infrastructure project, regulatory service and information programme.
- Store official government fee separately from optional CSC/operator service charges.
- Store a validity period for fees, eligibility, application windows and document rules.
- Record source URL, source type, source publication date, checked date and reviewer.

## Recommended future entities

`departments`, `agencies`, `portals`, `services`, `programmes`, `eligibility_rules`, `benefit_components`, `documents`, `document_rule_groups`, `geographic_scopes`, `government_resolutions`, `evidence`, `application_channels`, `fees`, `grievance_routes`, `dataset_releases`, `audit_events`.

Do not prematurely split every JSON field into a relational table. Preserve original source payloads and normalize the parts that require querying, reporting, validation or synchronization.
