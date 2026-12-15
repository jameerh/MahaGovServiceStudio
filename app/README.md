# MahaGov Services Studio — `app`

Offline-first Windows desktop application (PySide6 + SQLite) for exploring, searching, validating, and editing Maharashtra Government services and schemes.

## Structure

- `main.py` — Application entry point; initializes the local SQLite database and launches the PySide6 GUI.
- `core/` — Configuration, SQLite database layer, repository, JSON import/export, validation, and audit history.
- `ui/` — PySide6 desktop views (Overview dashboard, Service Explorer, Search, JSON/Service Editor, Data Quality).

## Running the Application

From the project root (`MahaGovServicesStudio/`):

```powershell
python -m app.main
```

Local data is stored under `%LOCALAPPDATA%\MahaGovServicesStudio\`:
- `maharashtra_services.sqlite3`
- `backups/`
- `exports/`
- `logs/`

## Running Tests

From the project root (`MahaGovServicesStudio/`):

```powershell
python -m pytest tests -v
```
