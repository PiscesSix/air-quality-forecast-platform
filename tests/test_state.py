import pytest

from tests.conftest import make_event


async def feed(state, n, **kw):
    for s in range(n):
        await state.ingest(make_event(s, **kw))


async def test_warming_up_then_forecast(fresh_state):
    await feed(fresh_state, 24)
    assert fresh_state.latest_forecasts() == []
    assert fresh_state.station_state("Dongsi") == "warming_up"
    await feed_from(fresh_state, 24, 25)
    fc = fresh_state.latest_forecasts()
    assert len(fc) == 12 and fresh_state.buffer_ready_stations() == 12
    r = [f for f in fc if f["station"] == "Dongsi"][0]
    assert r["horizon_hours"] == 1 and r["source_sequence"] == 24
    assert (r["forecast_time"] - r["observation_time"]).total_seconds() == 3600


async def feed_from(state, start, stop, **kw):
    for s in range(start, stop):
        await state.ingest(make_event(s, **kw))


async def test_duplicate_event_dropped(fresh_state):
    ev = make_event(0)
    assert await fresh_state.ingest(ev) == "processed"
    assert await fresh_state.ingest(ev) == "duplicate"
    assert fresh_state.event_count == 1
    assert fresh_state.station_buffer_points("Dongsi") == 1
    await fresh_state.ingest(make_event(1))
    assert await fresh_state.ingest(make_event(0)) == "duplicate"  # event cũ
    assert fresh_state.station_buffer_points("Dongsi") == 2


async def test_new_session_resets_buffer_and_sequence(fresh_state):
    await feed(fresh_state, 30, session="old")
    assert fresh_state.last_sequence == 29
    await fresh_state.ingest(make_event(0, session="new"))
    assert fresh_state.session_id == "new"
    assert fresh_state.last_sequence == 0
    assert fresh_state.station_buffer_points("Dongsi") == 1
    assert fresh_state.latest_forecasts() == []
    assert fresh_state.resets[-1]["reason"] == "session_changed"


async def test_time_discontinuity_resets(fresh_state):
    await feed(fresh_state, 30)
    # simulator quay vòng: cùng session, sequence tăng nhưng thời gian nhảy về đầu
    ev = make_event(0)
    ev["sequence"] = 30
    ev["cycle"] = 1
    await fresh_state.ingest(ev)
    assert fresh_state.station_buffer_points("Dongsi") == 1
    assert fresh_state.resets[-1]["reason"] == "time_discontinuity"


async def test_buffer_is_bounded(fresh_state):
    await feed(fresh_state, 60)
    assert fresh_state.station_buffer_points("Dongsi") == 48


async def test_forecast_error_computed_when_actual_arrives(fresh_state):
    await feed(fresh_state, 26)
    hist = fresh_state.station_history("Dongsi")
    assert hist[0]["actual_pm25"] is not None  # forecast từ seq 24 đã có thực tế ở seq 25
    # FakeModel dự báo pm25+1, quan trắc kế tiếp = pm25+1 (tăng 1/giờ) → sai số 0
    assert hist[0]["abs_error"] == pytest.approx(0.0)
    assert fresh_state.recent_mae("Dongsi") == pytest.approx(0.0)
