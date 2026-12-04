"""Vercel entrypoint: the same Starlette app as `uvicorn app.main:app`.

Vercel serves the built frontend (frontend/dist) from its CDN; this function answers /api/*,
/health, /ops and /static/*. Only /tmp is writable on Vercel, so the SQLite database and logs live
there. A new function instance starts with an empty /tmp, so it builds the database from Data_Pack;
a warm instance keeps scenario data until the reset button is pressed.
"""
import os
import sys

os.environ.setdefault("DB_PATH", "/tmp/nrw/nrw.db")
os.environ.setdefault("LOG_DIR", "/tmp/nrw/logs")
# Requests can land on different instances; the UI sends which scenarios it has applied and each
# instance rebuilds that state from the Data_Pack, so scenarios stay until the reset button is pressed.
os.environ.setdefault("SCENARIO_SYNC", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.main import app  # noqa: E402,F401
