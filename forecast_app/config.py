"""Cấu hình Forecast Service, đọc từ biến môi trường (xem .env.example)."""
import os
from pathlib import Path

try:  # .env chỉ để tiện chạy local; trên Render dùng env của service
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
SIMULATOR_URL = "https://beijing-observation-simulator.onrender.com"

OBSERVATION_HTTP_URL = os.getenv("OBSERVATION_HTTP_URL", SIMULATOR_URL).rstrip("/")
OBSERVATION_WS_URL = os.getenv(
    "OBSERVATION_WS_URL", SIMULATOR_URL.replace("https://", "wss://")
).rstrip("/")


def _path(name: str, default: str) -> Path:
    p = Path(os.getenv(name, default))
    return p if p.is_absolute() else BASE_DIR / p


MODEL_PATH = _path("MODEL_PATH", "artifacts/model.joblib")
FEATURE_COLUMNS_PATH = _path("FEATURE_COLUMNS_PATH", "artifacts/feature_columns.json")
METRICS_PATH = _path("METRICS_PATH", "artifacts/metrics.json")
MODEL_META_PATH = _path("MODEL_META_PATH", "artifacts/model_meta.json")
BUFFER_HOURS = int(os.getenv("BUFFER_HOURS", "48"))
FORECAST_HORIZON = int(os.getenv("FORECAST_HORIZON", "1"))
MODEL_VERSION = os.getenv("MODEL_VERSION", "rf-ensemble-v1")
MIN_POINTS = 25  # 24 giờ lookback + điểm hiện tại
HISTORY_LIMIT = int(os.getenv("HISTORY_LIMIT", "240"))  # số forecast giữ lại / trạm
