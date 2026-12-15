from __future__ import annotations
import sys
from PySide6.QtWidgets import QApplication,QMessageBox
from app.core.config import APP_NAME,user_data_dir,bundled_data_path
from app.core.database import Database
from app.core.repository import ServicesRepository
from app.ui.main_window import MainWindow

def main():
    app=QApplication(sys.argv); app.setApplicationName(APP_NAME); app.setOrganizationName("MahaGovStudio")
    db=Database(user_data_dir()/"maharashtra_services.sqlite3")
    repo=ServicesRepository(db)
    try:
        repo.bootstrap(bundled_data_path())
        window=MainWindow(db,repo); window.show()
        code=app.exec(); db.close(); return code
    except Exception as exc:
        QMessageBox.critical(None,"Startup error",str(exc)); db.close(); return 1

if __name__=="__main__": raise SystemExit(main())
