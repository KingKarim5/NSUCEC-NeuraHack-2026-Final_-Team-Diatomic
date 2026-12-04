from pathlib import Path
import os

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_PACK_DIR = ROOT_DIR / "Data_Pack"
BACKEND_DATA_DIR = ROOT_DIR / "backend" / "data"
DB_PATH = Path(os.getenv("WATER_LOSS_DB_PATH", str(BACKEND_DATA_DIR / "water_loss.db")))
