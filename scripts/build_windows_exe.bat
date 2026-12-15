@echo off
setlocal
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" (
  echo Run RUN_WINDOWS.bat once first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install pyinstaller
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --windowed --name MahaGovServicesStudio --add-data "data;data" --hidden-import app.core.database --hidden-import app.core.validation app\\main.py
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)
echo Build ready in dist\MahaGovServicesStudio
pause
