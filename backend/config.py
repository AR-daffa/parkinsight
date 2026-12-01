"""Konfigurasi path, zona waktu, dan kredensial backend ParkInsight."""

from __future__ import annotations

import os
from datetime import timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_env_file(BACKEND_DIR / ".env")
_load_env_file(PROJECT_ROOT / ".env")

DATA_DIR = Path(os.getenv("PARKINSIGHT_DATA_DIR", str(BACKEND_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "parkinsight.db"
DATABASE_URL = (
    os.getenv("DATABASE_URL") or os.getenv("PARKINSIGHT_DATABASE_URL") or ""
).strip()

ML_MODELS_DIR = (
    PROJECT_ROOT
    / "ml"
    / "kdd"
    / "artifacts"
    / "04_data_mining"
    / "output"
    / "04_models"
)
MODEL_METADATA_PATH = (
    PROJECT_ROOT
    / "ml"
    / "kdd"
    / "artifacts"
    / "05_evaluation"
    / "output"
    / "model_metadata.json"
)
OCCUPANCY_CSV_PATH = (
    PROJECT_ROOT
    / "ml"
    / "kdd"
    / "artifacts"
    / "02_preprocessing"
    / "output"
    / "02_occupancy_5min.csv"
)

WIB_TZ = timezone(timedelta(hours=7))

OPEN_HOUR = 6
CLOSE_HOUR = 22

DEFAULT_CAPACITIES = {"motor": 3000, "mobil": 50}
DEFAULT_THRESHOLDS = {"warningPct": 70, "criticalPct": 90}
PREDICTION_HORIZONS = (10, 15, 30)

ADMIN_USERNAME = os.getenv("PARKINSIGHT_ADMIN_USER", "admin")
ADMIN_PASSWORD = os.getenv("PARKINSIGHT_ADMIN_PASS", "admin123")
AUTH_SECRET = os.getenv("PARKINSIGHT_AUTH_SECRET", "parkinsight-triguna-secret-key-2026")
DEVICE_API_KEY = os.getenv("PARKINSIGHT_DEVICE_KEY", "")

_raw_cors_origins = os.getenv(
    "PARKINSIGHT_CORS_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000",
)
CORS_ORIGINS = [
    origin.strip()
    for origin in _raw_cors_origins.split(",")
    if origin.strip()
]
CORS_ORIGIN_REGEX = os.getenv(
    "PARKINSIGHT_CORS_ORIGIN_REGEX",
    r"https://.*\.vercel\.app",
)
