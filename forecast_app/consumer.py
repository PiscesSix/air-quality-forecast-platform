"""Consumer chạy nền: GET /live → backfill → WebSocket → ingest, reconnect exponential backoff."""
from __future__ import annotations

import asyncio
import json
import logging
import random

import httpx
import websockets

from . import config
from .state import RealtimeState

log = logging.getLogger("forecast.consumer")

MAX_BACKOFF = 60.0
HTTP_TIMEOUT = 60.0  # Render free cần 30–60s để thức dậy
BACKFILL_PAGE = 500


def next_backoff(current: float) -> float:
    return min(current * 2, MAX_BACKOFF)


async def backfill(state: RealtimeState, client: httpx.AsyncClient, http_url: str,
                   current: int) -> int:
    """Lấy các event còn thiếu qua /api/v1/live/events (chỉ trong BUFFER_HOURS gần nhất).

    `current` là sequence mới nhất đã biết của simulator."""
    after = max(state.last_sequence, current - state.buffer_hours - 1)
    total = 0
    while True:
        r = await client.get(f"{http_url}/api/v1/live/events",
                             params={"after_sequence": after, "limit": BACKFILL_PAGE})
        r.raise_for_status()
        body = r.json()
        if body["session_id"] != state.session_id:
            state.start_session(body["session_id"])
        events = body.get("events", [])
        for ev in events:
            await state.ingest(ev)
            after = max(after, int(ev["sequence"]))
        total += len(events)
        if len(events) < BACKFILL_PAGE:
            return total


async def run_once(state: RealtimeState, http_url: str, ws_url: str, connect=websockets.connect,
                   client_factory=httpx.AsyncClient) -> None:
    """Một vòng đời kết nối. Trả/raise khi WebSocket đóng."""
    state.set_consumer_state("connecting")
    async with client_factory(timeout=HTTP_TIMEOUT) as client:
        r = await client.get(f"{http_url}/api/v1/live")
        r.raise_for_status()
        session = r.json()
        state.start_session(session["session_id"])
        state.set_consumer_state("backfilling")
        n = await backfill(state, client, http_url, int(session.get("current_sequence", -1)))
        log.info("backfill %d events (session %s)", n, state.session_id)
        async with connect(f"{ws_url}/ws/v1/live", open_timeout=HTTP_TIMEOUT, ping_interval=20,
                           ping_timeout=30, max_size=2**22) as ws:
            state.set_consumer_state("connected")
            async for raw in ws:
                msg = json.loads(raw)
                kind = msg.get("event_type")
                if kind == "stream.connected":
                    sess = msg.get("session") or {}
                    if sess.get("session_id"):
                        state.start_session(sess["session_id"])
                        # simulator vẫn phát trong lúc ta mở WS → lấp khoảng thiếu bằng HTTP
                        await backfill(state, client, http_url, int(sess.get("current_sequence", -1)))
                elif kind == "air_quality.observation":
                    if (msg.get("session_id") == state.session_id and state.last_sequence >= 0
                            and int(msg["sequence"]) > state.last_sequence + 1):
                        await backfill(state, client, http_url, int(msg["sequence"]) - 1)
                    await state.ingest(msg)
    raise ConnectionError("WebSocket đã đóng")


async def consume_forever(state: RealtimeState, http_url: str | None = None,
                          ws_url: str | None = None, connect=websockets.connect,
                          client_factory=httpx.AsyncClient, sleep=asyncio.sleep) -> None:
    http_url = (http_url or config.OBSERVATION_HTTP_URL).rstrip("/")
    ws_url = (ws_url or config.OBSERVATION_WS_URL).rstrip("/")
    backoff = 1.0
    while True:
        events_before = state.event_count
        try:
            await run_once(state, http_url, ws_url, connect, client_factory)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — consumer không được chết
            log.warning("consumer lỗi: %r", exc)
            state.set_consumer_state("reconnecting", error=f"{type(exc).__name__}: {exc}")
        else:
            state.set_consumer_state("reconnecting")
        if state.event_count > events_before:
            backoff = 1.0  # đã nhận dữ liệu trong lần kết nối này
        delay = backoff * (0.8 + 0.4 * random.random())
        await sleep(delay)
        backoff = next_backoff(backoff)
