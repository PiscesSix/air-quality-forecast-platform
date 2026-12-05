import pytest
from fastapi.testclient import TestClient

from forecast_app.main import app
from tests.conftest import FakeModel, make_event


@pytest.fixture
def client(fresh_state):
    with TestClient(app) as c:  # lifespan chạy với DISABLE_CONSUMER=1
        app.state.state = fresh_state  # thay state bằng state dùng model giả
        app.state.model = FakeModel()
        yield c


def test_health_ok_when_no_data(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["model_loaded"] is True and body["consumer_connected"] is False
    assert body["buffer_ready_stations"] == 0 and body["latest_forecast_at"] is None


async def test_endpoints_with_data(client, fresh_state):
    for s in range(26):
        await fresh_state.ingest(make_event(s))
    fresh_state.set_consumer_state("connected")
    h = client.get("/health").json()
    assert h["consumer_connected"] and h["buffer_ready_stations"] == 12
    assert h["source_session_id"] == "sess-1" and h["last_sequence"] == 25
    latest = client.get("/api/v1/forecasts/latest").json()
    assert latest["status"] == "ready" and latest["count"] == 12
    st = client.get("/api/v1/forecasts/Dongsi").json()
    assert st["station"] == "Dongsi" and st["status"] == "ready"
    assert st["latest"]["predicted_pm25"] > 0 and len(st["history"]) == 2
    obs = client.get("/api/v1/observations/latest").json()
    assert obs["count"] == 12
    s = client.get("/api/v1/status").json()
    assert s["consumer_state"] == "connected" and s["overall_status"] == "ready"


def test_unknown_station_404(client):
    assert client.get("/api/v1/forecasts/Atlantis").status_code == 404


def test_warming_up_is_not_an_error(client):
    r = client.get("/api/v1/forecasts/latest")
    assert r.status_code == 200 and r.json()["status"] == "warming_up" and r.json()["count"] == 0
    st = client.get("/api/v1/forecasts/Dongsi").json()
    assert st["status"] == "warming_up" and st["latest"] is None


def test_dashboard_and_static(client):
    r = client.get("/")
    assert r.status_code == 200 and "stationSelect" in r.text and "/static/dashboard.js" in r.text
    assert client.get("/static/dashboard.js").status_code == 200
    assert client.get("/static/styles.css").status_code == 200
