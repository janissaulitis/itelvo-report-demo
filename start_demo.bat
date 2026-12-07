@echo off
REM Weekly support report demo - double-click to start.
REM First run: installs what it needs (about 5 minutes, needs internet). Later runs: starts in seconds, works offline.
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Install it from python.org (tick "Add Python to PATH"), then run this again.
  pause
  exit /b
)
if not exist ".venv" (
  echo First run: setting up, please wait...
  python -m venv .venv
  call .venv\Scripts\activate.bat
  python -m pip install --upgrade pip
  pip install -r requirements.txt
  python -m playwright install chromium
) else (
  call .venv\Scripts\activate.bat
)
streamlit run app.py
pause
