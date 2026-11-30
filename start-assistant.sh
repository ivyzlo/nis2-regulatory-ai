#!/bin/sh
# Starts the NIS2 question page on macOS or Linux. First run: creates the Python environment (about a minute).
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo "Setting up Python for the first time..."
    python3 -m venv .venv || { echo "Python 3 was not found. Install it from https://www.python.org/downloads/ and try again."; exit 1; }
    .venv/bin/python -m pip install --quiet -r requirements.txt
fi
echo "Starting the page. Press Ctrl+C here to stop."
.venv/bin/python eval/app.py
