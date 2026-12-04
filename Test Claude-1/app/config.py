"""Runtime configuration. Everything comes from environment variables; no secrets in code."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_PACK_DIR = Path(os.getenv("DATA_PACK_DIR", BASE_DIR / "Data_Pack"))
DB_PATH = os.getenv("DB_PATH", str(BASE_DIR / "data" / "nrw.db"))
LOG_DIR = Path(os.getenv("LOG_DIR", BASE_DIR / "logs"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
# Rebuild the database from Data_Pack on every start (keeps demos reproducible).
RESET_ON_START = os.getenv("RESET_ON_START", "1") == "1"
# Optional token protecting admin endpoints (reset, faults, scenario apply). Empty = open (local demo).
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
HISTORY_SEED = int(os.getenv("HISTORY_SEED", "2026"))
HISTORY_DAYS = int(os.getenv("HISTORY_DAYS", "42"))
MAX_BODY_BYTES = int(os.getenv("MAX_BODY_BYTES", str(2 * 1024 * 1024)))

APP_VERSION = "1.1.0"
POLICY_VERSION = "fusion-policy-1.4.0"
MODEL_VERSIONS = {
    "temporal": "temporal-nrw-1.3 (robust-z + CUSUM + IsolationForest + freshness)",
    "hydraulic": "hydraulic-stress-1.1 (pressure/demand rules + WO ageing)",
    "reports": "reports-nlp-1.3 (char TF-IDF dedup + BN/EN/Banglish lexicon + negation + gazetteer/DMA-name/learned landmarks)",
    "impact": "impact-mcda-1.0 (multi-criteria impact score)",
    "dispatch": "crew-greedy-1.0 (capacity-constrained assignment)",
}

# Confidence thresholds used by the policy and the UI
REVIEW_THRESHOLD = 0.60
HIGH_CONF = 0.75
