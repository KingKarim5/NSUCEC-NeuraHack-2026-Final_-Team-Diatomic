#!/usr/bin/env sh
# Linux / macOS, no Docker:  sh run.sh
set -e
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
echo "Starting NRW Command on http://localhost:8000"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log
