@echo off
rem Starts the NIS2 question page. First run: creates the Python environment (about a minute).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Setting up Python for the first time...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if not exist ".venv\Scripts\python.exe" (
        echo.
        echo Python 3 was not found. Install it from https://www.python.org/downloads/ and run this file again.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
)
echo Starting the page. Keep this window open while you use it; close it to stop.
".venv\Scripts\python.exe" eval\app.py
pause
