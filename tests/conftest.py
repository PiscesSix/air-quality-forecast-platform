import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["DISABLE_CONSUMER"] = "1"
# Database test: SQLite tạm; TEST_DATABASE_URL=postgresql://... để chạy cùng test trên PostgreSQL rỗng.
# DATABASE_URL trong .env / shell bị bỏ qua để test không bao giờ đụng dữ liệu thật.
import tempfile  # noqa: E402

os.environ["DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="forecast-tests-")) / "test.db")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "")
os.environ["JWT_SECRET"] = "test-secret-key-that-is-long-enough-for-hs256"
os.environ["SQL_VIEWER_USERS"] = "admin"
os.environ["ADMIN_PASSWORD"] = ADMIN_PASSWORD = "admin-test-pass"

from forecast_app.features import MEASUREMENTS  # noqa: E402

STATIONS = ["Aotizhongxin", "Changping", "Dingling", "Dongsi", "Guanyuan", "Gucheng",
            "Huairou", "Nongzhanguan", "Shunyi", "Tiantan", "Wanliu", "Wanshouxigong"]
T0 = datetime(2013, 3, 1, 0, 0)


class FakeModel:
    """Model giả (chỉ dùng trong test): dự báo = pm25 hiện tại + 1."""
    version = "fake"
    feature_columns: list = []

    def predict(self, feats):
        return [float(v) + 1.0 for v in feats["pm25"]]

    def info(self):
        return {"model_version": "fake"}


def make_event(seq, session="sess-1", cycle=0, pm25=None, t0=T0, stations=STATIONS):
    when = t0 + timedelta(hours=seq)
    obs = []
    for i, st in enumerate(stations):
        row = {k: 1.0 for k in MEASUREMENTS}
        row.update(station=st, pm25=float(10 + seq + i) if pm25 is None else pm25,
                   wind_direction="NW")
        obs.append(row)
    return {"event_type": "air_quality.observation", "schema_version": "1.0",
            "event_id": f"{session}-{seq:08d}", "session_id": session, "sequence": seq,
            "source_datetime": when.strftime("%Y-%m-%dT%H:%M:%S") + "+08:00",
            "cycle": cycle, "speed_seconds": 2.0, "observations": obs}


@pytest.fixture
def event():
    return make_event


@pytest.fixture
def fresh_state():
    from forecast_app.state import RealtimeState
    return RealtimeState(FakeModel(), buffer_hours=48, horizon=1, model_version="fake")
