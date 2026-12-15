"""Small CLI helper: export the currently installed local SQLite database to JSON."""
from pathlib import Path
from app.core.config import user_data_dir
from app.core.database import Database

if __name__ == "__main__":
    db=Database(user_data_dir()/"maharashtra_services.sqlite3")
    output=Path.cwd()/"maharashtra_services_export.json"
    db.export_document(output)
    print(output)
    db.close()
