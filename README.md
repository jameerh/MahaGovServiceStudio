# MahaGov Services Studio

A Windows-first, offline-first desktop foundation for exploring and maintaining the Maharashtra Government Services master dataset.

**Release:** 0.1.0 (working foundation)  
**Platform:** Windows 10/11 x64  
**UI:** PySide6  
**Local database:** SQLite  
**Source data:** `data/maharashtra_gov_services_master_tree_2026_v8.json`  
**Legacy studio:** `legacy/maharashtra_services_tree_studio.py`

## What is included

- Dashboard with portal, department, service and data-quality counts.
- Hierarchical portal → department → sub-department → service explorer.
- Full-text search over English, Marathi, IDs and service metadata.
- JSON detail viewer/editor for individual service records.
- Atomic SQLite import of the complete source JSON, preserving the original root document.
- Export back to the original JSON tree format.
- SQLite integrity check, JSON structural audit and duplicate-ID checks.
- Timestamped database backups and audit history.
- Offline-first local database with device identity, revision metadata, sync outbox/inbox and conflict records prepared for a future sync service.
- No cloud account, network dependency or remote sync is required in this release.

## Quick start (Windows)

1. Extract the ZIP to a writable folder (avoid `Program Files` for the first run).
2. Double-click `RUN_WINDOWS.bat`.
3. The launcher creates `.venv`, installs pinned dependencies, then starts the app.
4. On first run, the app imports the bundled v8 JSON into a local SQLite database under `%LOCALAPPDATA%\\MahaGovServicesStudio\\`.
5. Your source JSON is not modified. The application works from its own database copy.

Internet is required only for the first dependency installation. After dependencies are installed, the app can run offline.

### Manual setup

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m app.main
```

Python 3.11 or 3.12 x64 is recommended.

## Project layout

```text
MahaGovServicesStudio/
├── app/
│   ├── core/
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── repository.py
│   │   └── validation.py
│   ├── ui/
│   │   └── main_window.py
│   └── main.py
├── data/
│   └── maharashtra_gov_services_master_tree_2026_v8.json
├── legacy/
│   └── maharashtra_services_tree_studio.py
├── scripts/
│   ├── build_windows_exe.bat
│   └── export_database.py
├── tests/
│   └── test_core.py
├── RUN_WINDOWS.bat
├── requirements.txt
└── README.md
```

## Data model and storage

SQLite is the operational local store. The complete original JSON document is retained in `root_documents` so unknown or future fields are not discarded. A normalized `records` index provides searchable portal, department, sub-department and service rows while preserving each original object in `payload_json`.

Important tables:

- `root_documents`: complete source JSON and source hash.
- `records`: searchable hierarchical index; each row retains its original JSON payload and locator.
- `audit_events`: local change/import/export audit trail.
- `database_snapshots`: backup metadata.
- `devices`: local installation identity.
- `sync_outbox`, `sync_inbox`: future synchronization queues.
- `sync_conflicts`: future multi-device conflict resolution.
- `schema_migrations`: database schema evolution.

The application does not store citizen applications, Aadhaar numbers, bank account details or uploaded identity documents. Keep this database as a reference catalogue, not a citizen case-management database.

## Architecture decisions

### Desktop now, Android and cloud later

Use a modular monolith with clean boundaries:

1. **Presentation:** PySide6 desktop UI today; future Android UI can be a separate client.
2. **Application services:** import/export, search, validation, editing, backup and sync orchestration.
3. **Domain/data contracts:** stable IDs, record kinds, versioned JSON contracts and validation.
4. **Persistence adapters:** SQLite locally; future PostgreSQL/cloud repository.
5. **Synchronization:** outbox/inbox with idempotent operation IDs, device IDs, base revisions and conflict states.

Do not make Android read the desktop SQLite file directly. Android should have its own local SQLite database and communicate through a versioned API when cloud sync is introduced.

### Recommended future cloud topology

```text
Windows Desktop (PySide6) ── local SQLite ─┐
                                           ├── HTTPS API ── Auth ── Sync Service
Android App (Kotlin/Compose) ─ local DB ───┘                    │
                                                                ├── PostgreSQL
                                                                ├── Object storage (GR PDFs)
                                                                ├── Audit/event log
                                                                └── Admin/verification portal
```

Recommended future API: REST + OpenAPI, versioned `/api/v1`, OAuth2/OIDC authentication, role-based access, TLS, idempotency keys and server-side audit logs.

### Synchronization rules to retain

- Stable UUID/ULID IDs; never use array positions as permanent IDs.
- Every mutation gets an operation ID, device ID, timestamp and base revision.
- Sync is at-least-once with idempotent server processing.
- Never silently use last-write-wins for legal/eligibility/fee data.
- Conflicts require review or a field-specific merge policy.
- Soft deletion/tombstones are required so deletes propagate.
- Dataset releases should be signed/versioned and independently importable.
- Keep source evidence, reviewer, verification date and validity window on every claim.

## Current limitations (transparent)

- This is a working local desktop foundation, not a government-authorized portal or live application submission system.
- No live portal scraping, automatic scheme status, online payment or cloud synchronization is implemented.
- The bundled JSON is imported as supplied; the app does not certify its factual accuracy.
- Service editing is available through the raw JSON editor; edits are validated and saved to SQLite.
- The old PySide6 Tree Studio is preserved in `legacy/` for reference. The new application does not overwrite or silently alter it.
- First-run package installation requires internet unless dependencies are preinstalled.

## Tests

```powershell
python -m unittest discover -s tests -v
```

## Build a Windows executable

Run `scripts\\build_windows_exe.bat` after the application has run successfully. It uses PyInstaller to create a `dist\\MahaGovServicesStudio` folder. The database remains outside the executable under LocalAppData.

## Backup and recovery

Use **File → Create Backup** in the app. Backups are timestamped SQLite copies. Also periodically export the JSON master from **File → Export JSON** and copy the `backups` directory to a separate drive.

## Long-term roadmap

- **0.1:** Local SQLite, explorer, search, JSON editing, import/export, validation, backups.
- **0.2:** Schema registry, programme-specific editor forms, GR/evidence registry, Marathi translation review queue.
- **0.3:** District/taluka applicability, document rule engine, CSC workflow and fee verification.
- **0.4:** Signed data packages, change review, diff viewer and controlled publishing.
- **1.0:** API contract, identity/roles, PostgreSQL sync service, audit administration.
- **1.x:** Android Kotlin/Compose client with Room database and offline queue.
- **2.x:** Multi-device sync, conflict resolution UI, attachment/object storage and operational monitoring.

