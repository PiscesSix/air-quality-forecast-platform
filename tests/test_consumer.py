import json

import httpx

from forecast_app.consumer import consume_forever, next_backoff, run_once
from tests.conftest import make_event


class FakeWS:
    def __init__(self, messages, on_start=None):
        self.messages = messages
        self.on_start = on_start

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def __aiter__(self):
        async def gen():
            if self.on_start:
                self.on_start()
            for m in self.messages:
                yield json.dumps(m)
        return gen()


def make_client_factory(session, events, ceiling=None):
    def handler(request: httpx.Request):
        if request.url.path == "/api/v1/live":
            return httpx.Response(200, json=session)
        after = int(request.url.params["after_sequence"])
        evs = [e for e in events if e["sequence"] > after
               and (ceiling is None or e["sequence"] <= ceiling["v"])]
        return httpx.Response(200, json={"session_id": session["session_id"], "after_sequence": after,
                                         "count": len(evs), "events": evs})
    transport = httpx.MockTransport(handler)
    return lambda **kw: httpx.AsyncClient(transport=transport, **kw)


async def test_backfill_then_ws_dedupes(fresh_state):
    events = [make_event(s) for s in range(30)]
    session = {"session_id": "sess-1", "current_sequence": 29}
    ws_msgs = [{"event_type": "stream.connected", "session": session},
               events[28], events[29], make_event(30)]  # 28, 29 đã backfill → bị bỏ
    connect = lambda *a, **k: FakeWS(ws_msgs)
    try:
        await run_once(fresh_state, "http://x", "wss://x", connect, make_client_factory(session, events))
    except ConnectionError:
        pass
    assert fresh_state.last_sequence == 30
    assert fresh_state.event_count == 31
    assert len(fresh_state.latest_forecasts()) == 12


async def test_consumer_reconnects_with_backoff(fresh_state):
    sleeps = []
    calls = {"n": 0}

    def connect(*a, **k):
        calls["n"] += 1
        raise OSError("boom")

    async def fake_sleep(d):
        sleeps.append(d)
        if len(sleeps) >= 4:
            raise KeyboardInterrupt  # dừng vòng lặp trong test

    session = {"session_id": "sess-1", "current_sequence": 0}
    try:
        await consume_forever(fresh_state, "http://x", "wss://x", connect,
                              make_client_factory(session, [make_event(0)]), fake_sleep)
    except KeyboardInterrupt:
        pass
    assert calls["n"] == 4 and fresh_state.consumer_state == "reconnecting"
    assert fresh_state.last_error.startswith("OSError")
    assert fresh_state.reconnect_count == 4
    assert sleeps[0] < sleeps[-1] and next_backoff(60) == 60  # tăng dần, có trần


async def test_session_change_on_reconnect_resets(fresh_state):
    await fresh_state.ingest(make_event(5, session="old"))
    session = {"session_id": "new", "current_sequence": 2}
    events = [make_event(s, session="new") for s in range(3)]
    try:
        await run_once(fresh_state, "http://x", "wss://x", lambda *a, **k: FakeWS([]),
                       make_client_factory(session, events))
    except ConnectionError:
        pass
    assert fresh_state.session_id == "new" and fresh_state.last_sequence == 2


async def test_gap_between_backfill_and_ws_is_caught_up_not_reset(fresh_state):
    """Simulator phát thêm event trong lúc mở WebSocket → phải backfill phần thiếu, không reset."""
    events = [make_event(s) for s in range(40)]
    ceiling = {"v": 29}  # lúc backfill đầu, simulator mới tới 29
    session = {"session_id": "sess-1", "current_sequence": 29}
    ws_msgs = [{"event_type": "stream.connected", "session": {**session, "current_sequence": 35}},
               events[36], events[37]]  # WS bắt đầu ở 36; 30–35 chỉ có qua HTTP
    connect = lambda *a, **k: FakeWS(ws_msgs, on_start=lambda: ceiling.update(v=35))
    try:
        await run_once(fresh_state, "http://x", "wss://x", connect,
                       make_client_factory(session, events, ceiling))
    except ConnectionError:
        pass
    assert fresh_state.last_sequence == 37
    assert fresh_state.resets == []
    assert fresh_state.station_buffer_points("Dongsi") == 38
