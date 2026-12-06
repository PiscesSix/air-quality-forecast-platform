"""Tầng database: ghi từ consumer, chống trùng, sai số thực tế, auth, lịch sử, Excel, SQL chỉ đọc."""
import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from forecast_app.db import core
from forecast_app.db.store import DbSink
from forecast_app.main import app
from forecast_app.state import RealtimeState
from tests.conftest import ADMIN_PASSWORD, FakeModel, make_event


def count(table, where="1=1"):
    conn = core.connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]
    finally:
        conn.close()


@pytest.fixture
def state_db():
    sink = DbSink()
    return RealtimeState(FakeModel(), 48, 1, "fake-db", sink=sink), sink


async def test_events_are_persisted_and_scored(state_db):
    state, sink = state_db
    obs0, fc0 = count("observations", "session_id='sdb'"), count("forecasts", "session_id='sdb'")
    for s in range(27):
        await state.ingest(make_event(s, session="sdb"))
    assert count("observations", "session_id='sdb'") - obs0 == 27 * 12
    # dự báo bắt đầu từ event thứ 25 (seq 24) → seq 24, 25, 26 → 3 × 12
    assert count("forecasts", "session_id='sdb'") - fc0 == 3 * 12
    # dự báo của seq 24 đã có quan trắc thật ở seq 25 và 26 → có abs_error
    assert count("forecasts", "session_id='sdb' AND sequence=24 AND abs_error IS NOT NULL") == 12
    assert count("forecasts", "session_id='sdb' AND sequence=26 AND abs_error IS NOT NULL") == 0
    assert sink.errors == 0


async def test_replayed_event_does_not_duplicate_rows(state_db):
    state, sink = state_db
    for s in range(26):
        await state.ingest(make_event(s, session="sdup"))
    before = count("observations", "session_id='sdup'")
    # reconnect: state mới (RAM trống) nhận lại đúng các event cũ → DB không nhân đôi
    state2 = RealtimeState(FakeModel(), 48, 1, "fake-db", sink=sink)
    for s in range(26):
        await state2.ingest(make_event(s, session="sdup"))
    assert count("observations", "session_id='sdup'") == before
    assert count("forecasts", "session_id='sdup'") == 2 * 12


async def test_db_failure_never_breaks_ingest(monkeypatch, fresh_state):
    sink = DbSink()
    monkeypatch.setattr(core, "connect", lambda: (_ for _ in ()).throw(RuntimeError("db down")))
    state = RealtimeState(FakeModel(), 48, 1, "fake", sink=sink)
    assert await state.ingest(make_event(0, session="sfail")) == "processed"
    assert sink.errors == 1 and "db down" in sink.last_error


def test_prune_removes_old_rows(state_db):
    _, sink = state_db
    conn = core.connect()
    conn.execute("INSERT INTO observations (session_id, sequence, station, source_datetime, created_at)"
                 " VALUES ('old', 0, 'Dongsi', '2013-03-01T00:00:00+08:00', '2000-01-01T00:00:00Z')")
    conn.commit()
    conn.close()
    sink.prune()
    assert count("observations", "session_id='old'") == 0


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _auth(client, username="alice", password="secret123", register=True):
    if register:
        client.post("/api/v1/auth/register", json={"username": username, "password": password})
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_health_reports_database(client):
    body = client.get("/health").json()
    assert body["database_ok"] is True and body["database"]
    assert client.get("/api/v1/status").json()["database"]["errors"] == 0


def test_model_run_seeded_once(client):
    runs = client.get("/api/v1/db/model-runs").json()["runs"]
    assert len(runs) == 1 and runs[0]["metrics"], "bảng đánh giá mô hình phải được seed đúng một lần"
    assert {m["split"] for m in runs[0]["metrics"]} == {"valid", "test"}


def test_auth_register_login_me(client):
    h = _auth(client, "bob")
    me = client.get("/api/v1/auth/me", headers=h).json()
    assert me["username"] == "bob" and me["is_admin"] is False
    bad = client.post("/api/v1/auth/login", json={"username": "bob", "password": "wrong-pass"})
    assert bad.status_code == 401
    dup = client.post("/api/v1/auth/register", json={"username": "BOB", "password": "secret123"})
    assert dup.status_code == 409
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer x"}).status_code == 401


def test_passwords_are_hashed(client):
    _auth(client, "carol")
    conn = core.connect()
    h = conn.execute("SELECT password_hash FROM users WHERE username='carol'").fetchone()[0]
    conn.close()
    assert h.startswith("$2") and "secret123" not in h


def test_history_and_summary_endpoints(client):
    body = client.get("/api/v1/db/forecasts?page_size=5").json()
    assert body["page_size"] == 5 and body["pages"] >= 1
    assert client.get("/api/v1/db/forecasts?date_from=2026-02-01&date_to=2026-01-01").status_code == 422
    s = client.get("/api/v1/db/summary").json()
    assert {"observations", "forecasts", "users", "model_runs"} <= set(s["counts"])


async def test_summary_has_mae_by_station(client, state_db):
    state, _ = state_db
    for s in range(28):
        await state.ingest(make_event(s, session="smae"))
    summary = client.get("/api/v1/db/summary").json()
    assert summary["scored_forecasts"] >= 12
    row = next(r for r in summary["by_station"] if r["station"] == "Dongsi")
    assert row["mae"] is not None and row["rmse"] >= row["mae"]
    only = client.get("/api/v1/db/forecasts?station=Dongsi&scored_only=true&page_size=200").json()
    assert only["items"] and all(i["station"] == "Dongsi" and i["abs_error"] is not None
                                 for i in only["items"])


def test_export_requires_login_and_returns_xlsx(client):
    assert client.get("/api/v1/export/forecasts.xlsx").status_code == 401
    res = client.get("/api/v1/export/forecasts.xlsx?scored_only=true", headers=_auth(client, "dave"))
    assert res.status_code == 200 and "attachment" in res.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(res.content))
    assert wb.sheetnames == ["Dự báo đã lưu", "Theo trạm", "Bộ lọc"]


@pytest.fixture
def admin(client):
    return _auth(client, "admin", ADMIN_PASSWORD, register=False)


def test_only_admin_can_use_sql_page(client, admin):
    assert client.get("/api/v1/sql/tables").status_code == 401
    assert client.get("/api/v1/sql/tables", headers=_auth(client, "erin")).status_code == 403
    tables = client.get("/api/v1/sql/tables", headers=admin).json()["tables"]
    names = {t["name"] for t in tables}
    assert {"users", "observations", "forecasts", "model_runs", "model_metrics"} <= names
    assert "password_hash" not in next(t for t in tables if t["name"] == "users")["columns"]
    assert client.get("/api/v1/sql/tables/nope", headers=admin).status_code == 404


def test_admin_name_is_reserved(client):
    res = client.post("/api/v1/auth/register", json={"username": "Admin", "password": "secret123"})
    assert res.status_code == 409


def test_password_hash_never_returned(client, admin):
    assert client.post("/api/v1/sql/query", headers=admin,
                       json={"sql": "SELECT password_hash FROM users"}).status_code == 400
    res = client.post("/api/v1/sql/query", headers=admin, json={"sql": "SELECT * FROM users"})
    assert res.status_code == 200
    assert all("$2b$" not in str(v) for row in res.json()["rows"] for v in row)


@pytest.mark.parametrize("sql", [
    "DELETE FROM forecasts", "UPDATE users SET username='x'", "DROP TABLE forecasts",
    "SELECT 1; DELETE FROM forecasts", "SELECT 1; COMMIT; DROP TABLE forecasts",
    "WITH g AS (DELETE FROM forecasts RETURNING id) SELECT * FROM g"])
def test_sql_writes_rejected(client, admin, sql):
    before = count("forecasts")
    assert client.post("/api/v1/sql/query", headers=admin, json={"sql": sql}).status_code == 400
    assert count("forecasts") == before


def test_sql_select_works(client, admin):
    res = client.post("/api/v1/sql/query", headers=admin,
                      json={"sql": "SELECT station, COUNT(*) AS n FROM observations GROUP BY station"})
    assert res.status_code == 200 and res.json()["columns"] == ["station", "n"]
