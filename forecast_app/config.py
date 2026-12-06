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

# ------------------------------------------------------------------ Database
# DATABASE_URL (Render Postgres) → PostgreSQL; để trống → SQLite tại DB_PATH.
DATABASE_URL = os.getenv("DATABASE_URL") or None
DB_PATH = os.getenv("DB_PATH", "data/app.db")
DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "5"))
DB_ENABLED = os.getenv("DB_ENABLED", "1") != "0"
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "720"))
SQL_VIEWER_USERS = [u.strip().lower() for u in os.getenv("SQL_VIEWER_USERS", "admin").split(",")
                    if u.strip()]
APP_TZ_OFFSET_HOURS = float(os.getenv("APP_TZ_OFFSET_HOURS", "7"))


def database_url() -> str | None:
    return os.getenv("DATABASE_URL") or None  # đọc lúc gọi để test ghi đè được


def db_path() -> Path:
    p = Path(os.getenv("DB_PATH", DB_PATH))
    return p if p.is_absolute() else BASE_DIR / p


def jwt_secret() -> str:
    """Khoá ký JWT. Không có JWT_SECRET thì sinh khoá tạm theo tiến trình."""
    import secrets

    secret = os.getenv("JWT_SECRET")
    if not secret:
        secret = secrets.token_urlsafe(48)
        os.environ["JWT_SECRET"] = secret
        print("[config] CẢNH BÁO: chưa đặt JWT_SECRET, dùng khoá tạm.")
    return secret
DB_RETENTION_HOURS = int(os.getenv("DB_RETENTION_HOURS", "72"))  # xoá observations/forecasts cũ hơn
