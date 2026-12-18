from __future__ import annotations
import os
from pathlib import Path

APP_NAME = "MahaGovServicesStudio"
APP_VERSION = "0.3.0-dev"
SCHEMA_VERSION = 3

def user_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        path = Path(base) / APP_NAME
    else:
        path = Path.home() / f".{APP_NAME}"
    path.mkdir(parents=True, exist_ok=True)
    for name in ("backups", "logs", "exports", "gr_documents"):
        (path / name).mkdir(exist_ok=True)
    return path

def bundled_data_path() -> Path:
    import sys
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / "data" / "maharashtra_gov_services_master_tree_2026_v8.json"
