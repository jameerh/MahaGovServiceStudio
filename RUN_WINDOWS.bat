@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python launcher not found. Install Python 3.11 or 3.12 x64 from python.org.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  py -3.11 -m venv .venv
  if errorlevel 1 py -3.12 -m venv .venv
  if errorlevel 1 (
    echo Could not create virtual environment. Install Python 3.11/3.12 x64.
    pause
    exit /b 1
  )
)
echo Installing/checking dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Dependency installation failed. Check internet connection and try again.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m app.main
if errorlevel 1 (
  echo Application exited with an error.
  pause
)
endlocal
