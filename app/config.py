"""Runtime configuration. Everything comes from environment variables; no secrets in code."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path):
    """Minimal .env loader (KEY=VALUE lines). Real environment variables always win."""
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass


_load_dotenv(BASE_DIR / ".env")

DATA_PACK_DIR = Path(os.getenv("DATA_PACK_DIR", BASE_DIR / "Data_Pack"))
DB_PATH = os.getenv("DB_PATH", str(BASE_DIR / "data" / "nrw.db"))
LOG_DIR = Path(os.getenv("LOG_DIR", BASE_DIR / "logs"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
# 0 (default): keep the database across restarts, so scenario data stays until the operator resets
# (UI "Back to normal baseline" / POST /api/admin/reset, which reads the Data_Pack CSV files again).
# An empty database is always built from the Data_Pack. 1 = rebuild from the Data_Pack on every start.
RESET_ON_START = os.getenv("RESET_ON_START", "0") == "1"
# 1 = follow the X-Scenario-State header the UI sends (baseline + applied scenarios), rebuilding that
# state on whichever instance answers. For hosts that run several stateless instances (Vercel).
SCENARIO_SYNC = os.getenv("SCENARIO_SYNC", "0") == "1"
# Optional token protecting admin endpoints (reset, faults, scenario apply). Empty = open (local demo).
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
HISTORY_SEED = int(os.getenv("HISTORY_SEED", "2026"))
HISTORY_DAYS = int(os.getenv("HISTORY_DAYS", "42"))
MAX_BODY_BYTES = int(os.getenv("MAX_BODY_BYTES", str(2 * 1024 * 1024)))
# Basemap for the operator UI (Stadia Maps). The key is sent to the browser - restrict it to your
# domains in the Stadia dashboard. Empty key still works on localhost.
STADIA_API_KEY = os.getenv("STADIA_API_KEY", "")
MAP_STYLE = os.getenv("MAP_STYLE", "alidade_smooth_dark")
MAP_STYLE_LIGHT = os.getenv("MAP_STYLE_LIGHT", "alidade_smooth")
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", BASE_DIR / "frontend" / "dist"))

APP_VERSION = "2.0.0"
POLICY_VERSION = "fusion-policy-1.5.0"
MODEL_VERSIONS = {
    "temporal": "temporal-nrw-1.4 (robust-z + CUSUM + IsolationForest + demand-adjusted night-flow regression)",
    "hydraulic": "hydraulic-stress-1.2 (pressure/demand rules + WO ageing + recent repairs)",
    "reports": "reports-nlp-2.0 (lexicon+negation ensembled with TF-IDF/LR intent model; phonetic cross-script "
               "dedup; fuzzy phonetic gazetteer)",
    "intent_model": "intent-tfidf-lr-1.0 (concept + phonetic-skeleton TF-IDF, one-vs-rest logistic regression, "
                    "weakly supervised on pack-specific templates)",
    "impact": "impact-mcda-1.1 (multi-criteria impact score; NLP-resolved report locations)",
    "diagnosis": "diagnosis-bayes-1.1 (differential diagnosis, reliability-tempered evidence, expected-utility step)",
    "dispatch": "crew-assign-2.0 (optimal assignment, Hungarian algorithm, capacity + skill + zone constraints)",
}

# Confidence thresholds used by the policy and the UI
REVIEW_THRESHOLD = 0.60
HIGH_CONF = 0.75
