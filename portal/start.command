#!/bin/bash
# Double-click on macOS (or run ./portal/start.command) to start the BATMAN portal.
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "First run: creating Python environment..."
  python3 -m venv .venv || { echo "python3 not found. Install from https://www.python.org"; read; exit 1; }
  ./.venv/bin/pip install -q -r requirements.txt
fi
( sleep 2; open "http://127.0.0.1:${BATMAN_PORT:-8050}" ) &
./.venv/bin/python server.py
