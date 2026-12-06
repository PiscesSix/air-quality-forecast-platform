"""Trạng thái realtime trong RAM: buffer quan trắc, lịch sử dự báo, trạng thái consumer."""
from __future__ import annotations

import asyncio
import threading
from collections import deque
from datetime import datetime, timedelta, timezone

import pandas as pd

from .features import MEASUREMENTS, MIN_POINTS, build_latest_features

TZ_LOCAL = timezone(timedelta(hours=8))  # giờ Bắc Kinh, trùng timezone của simulator
RECENT_ERRORS = 24  # MAE gần đây tính trên 24 forecast đã có quan trắc thật


def parse_source_datetime(value: str) -> datetime:
    """'2013-03-01T03:00:00+08:00' → datetime giờ địa phương, không tz (như lúc train)."""
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is not None:
        dt = dt.astimezone(TZ_LOCAL).replace(tzinfo=None)
    return dt


def _num(v):
    return None if v is None or (isinstance(v, float) and v != v) else float(v)


class RealtimeState:
    def __init__(self, model, buffer_hours: int = 48, horizon: int = 1,
                 model_version: str = "rf-ensemble-v1", history_limit: int = 240,
                 sink=None):
        self.model = model
        self.sink = sink  # DbSink (hoặc None): lưu quan trắc/dự báo vào database
        self.buffer_hours = buffer_hours
        self.horizon = horizon
        self.model_version = model_version
        self.history_limit = history_limit
        self.lock = threading.RLock()
        # trạng thái consumer
        self.consumer_state = "starting"  # starting|connecting|backfilling|connected|reconnecting
        self.last_error: str | None = None
        self.reconnect_count = 0
        self.last_event_at: datetime | None = None
        self.resets: list[dict] = []  # nhật ký reset gần đây
        self.session_id: str | None = None
        self._clear_data()

    # ------------------------------------------------------------------ nội bộ
    def _clear_data(self) -> None:
        self.last_sequence = -1
        self.last_source_dt: datetime | None = None
        self.cycle: int | None = None
        self.event_count = 0
        self.buffers: dict[str, deque] = {}
        self.history: dict[str, deque] = {}
        self.latest_obs: dict[str, dict] = {}
        self.station_status: dict[str, str] = {}
        self.latest_forecast_at: datetime | None = None

    def reset(self, reason: str, session_id: str | None = None) -> None:
        with self.lock:
            self.resets.append({"at": datetime.now(timezone.utc).isoformat(), "reason": reason,
                                "session_id": session_id or self.session_id})
            self.resets = self.resets[-10:]
            self._clear_data()
            if session_id is not None:
                self.session_id = session_id

    def start_session(self, session_id: str) -> bool:
        """Gọi khi biết session_id hiện tại; trả True nếu là session mới (đã reset)."""
        with self.lock:
            if self.session_id is not None and session_id != self.session_id:
                self.reset("session_changed", session_id)
                return True
            self.session_id = session_id
            return False

    def set_consumer_state(self, state: str, error: str | None = None) -> None:
        with self.lock:
            if state == "reconnecting":
                self.reconnect_count += 1
            self.consumer_state = state
            if error is not None:
                self.last_error = error
            elif state == "connected":
                self.last_error = None

    @property
    def connected(self) -> bool:
        return self.consumer_state == "connected"

    # ------------------------------------------------------------------ ingest
    async def ingest(self, event: dict) -> str:
        """Xử lý 1 event quan trắc. Trả: duplicate | processed."""
        with self.lock:
            session_id = event["session_id"]
            sequence = int(event["sequence"])
            if self.session_id is not None and session_id != self.session_id:
                self.reset("session_changed", session_id)
            self.session_id = session_id
            if sequence <= self.last_sequence:
                return "duplicate"  # trùng (session_id, sequence) hoặc event cũ
            when = parse_source_datetime(event["source_datetime"])
            continuous = (self.last_source_dt is not None
                          and when - self.last_source_dt == timedelta(hours=1))
            if self.last_source_dt is not None and not continuous:
                # mất event / simulator quay vòng (cycle mới) → thời gian không liên tục
                self.reset("time_discontinuity", session_id)
            self.last_sequence = sequence
            self.last_source_dt = when
            self.cycle = event.get("cycle")
            self.event_count += 1
            self.last_event_at = datetime.now(timezone.utc)
            actuals: list[dict] = []
            obs_rows = [self._append(ob, when, actuals) for ob in event.get("observations", [])]
            frames = self._ready_frames()
            session_for_forecast = (session_id, sequence, when)
        forecasts = await asyncio.to_thread(self._compute, frames) if self.model else []
        stored: list[dict] = []
        with self.lock:
            if self.session_id == session_for_forecast[0] and self.last_sequence == sequence:
                stored = self._store_forecasts(forecasts, *session_for_forecast)
            # else: đã bị reset/ghi đè trong lúc tính → không lưu dự báo của event cũ
        if self.sink is not None:
            await self.sink.save({"session_id": session_id, "sequence": sequence,
                                  "observations": obs_rows, "forecasts": stored,
                                  "actuals": actuals})
        return "processed"

    def _append(self, ob: dict, when: datetime, actuals: list | None = None) -> dict:
        station = ob["station"]
        row = {"station": station, "source_datetime": when}
        for col in MEASUREMENTS:
            row[col] = _num(ob.get(col))
        buf = self.buffers.setdefault(station, deque(maxlen=self.buffer_hours))
        buf.append(row)
        row_out = {**row, "wind_direction": ob.get("wind_direction")}
        self.latest_obs[station] = row_out
        # nếu quan trắc này là "thực tế" của một dự báo trước đó → tính sai số
        hist = self.history.get(station)
        if hist and row["pm25"] is not None:
            for rec in reversed(hist):
                if rec["forecast_time"] == when and rec["actual_pm25"] is None:
                    rec["actual_pm25"] = row["pm25"]
                    rec["abs_error"] = abs(rec["predicted_pm25"] - row["pm25"])
                    if actuals is not None:
                        actuals.append({"session_id": rec["source_session_id"],
                                        "sequence": rec["source_sequence"], "station": station,
                                        "actual_pm25": rec["actual_pm25"],
                                        "abs_error": rec["abs_error"]})
                    break
                if rec["forecast_time"] < when:
                    break
        return row_out

    def _ready_frames(self) -> dict[str, pd.DataFrame]:
        frames = {}
        for station, buf in self.buffers.items():
            if len(buf) >= MIN_POINTS:
                frames[station] = pd.DataFrame(list(buf))
        return frames

    def _compute(self, frames: dict[str, pd.DataFrame]) -> list[dict]:
        feats = build_latest_features(frames)
        if feats.empty:
            return []
        preds = self.model.predict(feats)
        return [{"station": r["station"], "observation_time": r["source_datetime"],
                 "observed_pm25": _num(r["pm25"]), "predicted_pm25": float(p)}
                for (_, r), p in zip(feats.iterrows(), preds)]

    def _store_forecasts(self, forecasts: list[dict], session_id: str, sequence: int,
                         when: datetime) -> list[dict]:
        got = set()
        stored = []
        for f in forecasts:
            st = f["station"]
            got.add(st)
            rec = {**f, "forecast_time": f["observation_time"] + timedelta(hours=self.horizon),
                   "horizon_hours": self.horizon, "model_version": self.model_version,
                   "source_session_id": session_id, "source_sequence": sequence,
                   "actual_pm25": None, "abs_error": None}
            self.history.setdefault(st, deque(maxlen=self.history_limit)).append(rec)
            stored.append(rec)
            self.station_status[st] = "ready"
        for st, buf in self.buffers.items():
            if st not in got:
                self.station_status[st] = ("warming_up" if len(buf) < MIN_POINTS
                                           else "insufficient_data")
        if forecasts:
            self.latest_forecast_at = datetime.now(timezone.utc)
        return stored

    # ------------------------------------------------------------------ đọc
    def _to_local(self, dt: datetime) -> datetime:
        return dt.replace(tzinfo=TZ_LOCAL)

    def _public(self, rec: dict) -> dict:
        out = dict(rec)
        out["observation_time"] = self._to_local(rec["observation_time"])
        out["forecast_time"] = self._to_local(rec["forecast_time"])
        return out

    def latest_forecasts(self) -> list[dict]:
        with self.lock:
            return [self._public(h[-1]) for h in self.history.values() if h]

    def station_history(self, station: str) -> list[dict]:
        with self.lock:
            return [self._public(r) for r in self.history.get(station, [])]

    def latest_observations(self) -> list[dict]:
        with self.lock:
            return [{**o, "source_datetime": self._to_local(o["source_datetime"])}
                    for o in self.latest_obs.values()]

    def station_buffer_points(self, station: str) -> int:
        with self.lock:
            return len(self.buffers.get(station, ()))

    def station_state(self, station: str) -> str:
        with self.lock:
            if station not in self.buffers:
                return "warming_up"
            return self.station_status.get(station, "warming_up")

    def recent_mae(self, station: str | None = None) -> float | None:
        with self.lock:
            stations = [station] if station else list(self.history)
            errs = []
            for st in stations:
                e = [r["abs_error"] for r in self.history.get(st, ()) if r["abs_error"] is not None]
                errs.extend(e[-RECENT_ERRORS:])
            return sum(errs) / len(errs) if errs else None

    def buffer_ready_stations(self) -> int:
        with self.lock:
            return sum(1 for b in self.buffers.values() if len(b) >= MIN_POINTS)

    def overall_status(self) -> str:
        with self.lock:
            if self.latest_forecast_at is not None:
                return "ready"
            return "warming_up"

    def status(self) -> dict:
        with self.lock:
            return {
                "consumer_state": self.consumer_state,
                "consumer_connected": self.connected,
                "overall_status": self.overall_status(),
                "source_session_id": self.session_id,
                "last_sequence": self.last_sequence,
                "source_datetime": (self._to_local(self.last_source_dt)
                                    if self.last_source_dt else None),
                "cycle": self.cycle,
                "event_count": self.event_count,
                "buffer_hours": self.buffer_hours,
                "required_points": MIN_POINTS,
                "buffer_points": {s: len(b) for s, b in self.buffers.items()},
                "buffer_ready_stations": self.buffer_ready_stations(),
                "station_status": dict(self.station_status),
                "reconnect_count": self.reconnect_count,
                "last_error": self.last_error,
                "last_event_at": self.last_event_at,
                "latest_forecast_at": self.latest_forecast_at,
                "recent_mae": self.recent_mae(),
                "recent_mae_by_station": {s: self.recent_mae(s) for s in self.history},
                "recent_resets": list(self.resets),
            }
