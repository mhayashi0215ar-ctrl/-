@echo off
setlocal

REM Create venv if it doesn't exist
if not exist venv (
  py -m venv venv
)

REM Upgrade pip and install requirements
venv\Scripts\python -m pip install --upgrade pip
venv\Scripts\pip install -r requirements.txt

REM Set env vars (change passcode if needed)
if "%ADMIN_PASSCODE%"=="" set ADMIN_PASSCODE=1234
if "%PORT%"=="" set PORT=8000

REM Run app
venv\Scripts\python app.py

endlocal
