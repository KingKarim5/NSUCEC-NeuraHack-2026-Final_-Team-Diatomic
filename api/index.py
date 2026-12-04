"""Vercel entrypoint: the same Starlette app as `uvicorn app.main:app`.

Vercel serves the built frontend (frontend/dist) from its CDN; this function answers /api/*,
/health, /ops and /static/*. Only /tmp is writable on Vercel, so the SQLite database and logs live
there. Each function instance rebuilds the demo database from Data_Pack when it starts.
"""
import os
import sys

os.environ.setdefault("DB_PATH", "/tmp/nrw/nrw.db")
os.environ.setdefault("LOG_DIR", "/tmp/nrw/logs")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.main import app  # noqa: E402,F401
