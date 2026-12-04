"""Export the extended metrics history (pack rows + labelled synthetic baseline) to synthetic_data/.

    python -m scripts.export_synthetic

Rebuilds a throw-away database from Data_Pack with the same seed the platform uses, so the files
match what the running system analyses. Output:
  synthetic_data/dma_metrics_extended.csv   every metrics row, with source + is_generated
  synthetic_data/synthetic_history_only.csv only the generated rows (is_generated=1)
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
tmp = tempfile.mkdtemp()
os.environ.setdefault("DB_PATH", str(Path(tmp) / "export.db"))
os.environ.setdefault("LOG_DIR", str(Path(tmp) / "logs"))

from app.engine import Engine  # noqa: E402
from app.main import METRICS_EXPORT_SQL, metrics_extended_csv  # noqa: E402


def main():
    eng = Engine()
    eng.bootstrap(reset=True)
    rows = eng.db.query(METRICS_EXPORT_SQL)
    out = ROOT / "synthetic_data"
    out.mkdir(exist_ok=True)
    (out / "dma_metrics_extended.csv").write_text(metrics_extended_csv(rows), encoding="utf-8", newline="")
    gen = [r for r in rows if r["is_generated"]]
    (out / "synthetic_history_only.csv").write_text(metrics_extended_csv(gen), encoding="utf-8", newline="")
    dmas = sorted({r["dma_id"] for r in gen})
    print(f"{len(rows)} rows ({len(gen)} synthetic across {len(dmas)} DMAs) -> {out}")


if __name__ == "__main__":
    main()
