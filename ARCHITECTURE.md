# Architecture and long-term engineering decisions

## 1. Product boundary

MahaGov Services Studio is a reference-data management product. It is not an application-filing robot and must not collect citizen credentials or store citizen case files in the master catalogue.

The master dataset contains portals, departments, services, scheme/programme records, document rules, application instructions, official references, geography and operational metadata.

## 2. Layered architecture

```text
┌────────────────────────────────────────────────────────────────┐
│ Presentation                                                   │
│ Windows: PySide6 UI  |  Future Android: Kotlin + Compose       │
└──────────────────────────────┬─────────────────────────────────┘
                               │ Application interfaces
┌──────────────────────────────▼─────────────────────────────────┐
│ Application services                                           │
│ Search | Import | Export | Validation | Edit | Backup | Sync   │
└──────────────────────────────┬─────────────────────────────────┘
                               │ Domain contracts
┌──────────────────────────────▼─────────────────────────────────┐
│ Domain                                                         │
│ Portal | Department | Service | Programme | Evidence | GR      │
│ Eligibility | Documents | Geography | Lifecycle | Audit        │
└──────────────────────────────┬─────────────────────────────────┘
                               │ Repository ports
┌──────────────────────────────▼─────────────────────────────────┐
│ Persistence adapters                                           │
│ Current: SQLite + JSON payload preservation                    │
│ Future: Android Room | Cloud PostgreSQL | Object storage       │
└────────────────────────────────────────────────────────────────┘
```

Keep UI code out of domain and persistence modules. A future Android client should implement the same API/data contracts, not reuse PySide code or open the desktop SQLite file.

## 3. Current local database

- SQLite WAL mode, foreign keys enabled, FULL synchronous writes.
- Full JSON source retained as a single canonical document.
- Indexed record rows for portal, department, sub-department and service.
- Stable record IDs and JSON locators.
- Audit event log and schema migration table.
- Local device UUID.
- Sync outbox/inbox/conflict tables reserved for later cloud synchronization.

SQLite is appropriate for one local installation and modest concurrent use. It is not a shared network database. Do not place the live SQLite database on OneDrive/Dropbox/network shares for multi-device concurrent writes.

## 4. Future cloud architecture

Recommended service topology:

- API gateway / reverse proxy with TLS.
- Identity provider using OAuth2/OIDC; MFA for administrators.
- Application API (versioned REST + OpenAPI).
- PostgreSQL as authoritative multi-user store.
- Object storage for GR PDFs, source attachments and signed dataset releases.
- Background workers for source verification reminders and change processing.
- Append-only audit trail.
- Admin/reviewer web console.
- Monitoring, backups, restore drills and security alerts.

The server, not a client, assigns canonical server revisions. Clients keep local working copies and a durable outbox.

## 5. Android client

Recommended future Android stack:

- Kotlin + Jetpack Compose.
- Room database for offline-first local cache.
- Repository pattern and use cases shared conceptually with desktop.
- WorkManager for retryable background sync.
- Encrypted storage for authentication tokens.
- No embedded cloud admin credentials.
- Same stable IDs and API contracts as Windows.

Android should remain fully useful offline for search, checklists and read-only data. Editing should be permission-controlled and queued until sync is available.

## 6. Dataset lifecycle

Use explicit release states:

`DRAFT → REVIEW → VERIFIED → PUBLISHED → SUPERSEDED`

Every official claim should have source evidence and a validity window. Changes to fees, eligibility, subsidy, documents, RTS timelines and application windows require stronger review than copy edits.

Never infer a live application window from a scheme appearing on a department page.

## 7. Deployment and operations

- Keep the database in `%LOCALAPPDATA%`, not beside the executable.
- Back up before import, bulk edit or schema migration.
- Export a JSON release after approval.
- Test migrations against a copy before production rollout.
- Keep source files and release artifacts version-controlled.
- Use signed installer/executable releases once code signing is arranged.
