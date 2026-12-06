"""Ghi quan trắc, dự báo và sai số thực tế vào database; seed bảng đánh giá mô hình.

Ghi dữ liệu là "best effort": lỗi database chỉ được log, không bao giờ làm consumer dừng
hay làm dashboard mất dữ liệu realtime (RAM vẫn là nguồn chính cho dashboard).
Mọi INSERT dùng ON CONFLICT DO NOTHING trên (session_id, sequence, station[, horizon])
nên backfill / reconnect ghi lại event cũ không tạo bản ghi trùng.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

from .. import config
from ..features import MEASUREMENTS
from . import core

log = logging.getLogger("forecast.db")

PRUNE_EVERY = 500  # số lần save giữa hai lần dọn dữ liệu cũ

OBS_COLUMNS = ["session_id", "sequence", "station", "source_datetime", *MEASUREMENTS,
               "wind_direction", "created_at"]
OBS_SQL = (f"INSERT INTO observations ({', '.join(OBS_COLUMNS)}) "
           f"VALUES ({', '.join('?' * len(OBS_COLUMNS))}) "
           "ON CONFLICT (session_id, sequence, station) DO NOTHING")
FC_SQL = ("INSERT INTO forecasts (session_id, sequence, station, observation_time, forecast_time, "
          "horizon_hours, observed_pm25, predicted_pm25, model_version, created_at) "
          "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
          "ON CONFLICT (session_id, sequence, station, horizon_hours) DO NOTHING")
ACTUAL_SQL = ("UPDATE forecasts SET actual_pm25 = ?, abs_error = ? "
              "WHERE session_id = ? AND sequence = ? AND station = ? AND actual_pm25 IS NULL")


def iso_local(dt: datetime) -> str:
    """datetime naive giờ Bắc Kinh → '2013-03-01T03:00:00+08:00' (như simulator)."""
    return dt.replace(tzinfo=timezone(timedelta(hours=8))).isoformat()


class DbSink:
    """Được RealtimeState gọi sau mỗi event: lưu quan trắc, dự báo mới và sai số vừa tính được."""

    def __init__(self, retention_hours: int | None = None) -> None:
        self.retention_hours = (config.DB_RETENTION_HOURS if retention_hours is None
                                else retention_hours)
        self.saved_events = 0
        self.errors = 0
        self.last_error: str | None = None

    async def save(self, batch: dict) -> None:
        try:
            await asyncio.to_thread(self._save_sync, batch)
        except Exception as exc:  # noqa: BLE001 — DB hỏng không được làm chết consumer
            self.errors += 1
            self.last_error = f"{type(exc).__name__}: {exc}"
            log.warning("không ghi được database: %r", exc)

    def _save_sync(self, batch: dict) -> None:
        now = core.utc_now()
        conn = core.connect()
        try:
            conn.executemany(OBS_SQL, [
                (batch["session_id"], batch["sequence"], o["station"], iso_local(o["source_datetime"]),
                 *[o.get(c) for c in MEASUREMENTS], o.get("wind_direction"), now)
                for o in batch["observations"]])
            conn.executemany(FC_SQL, [
                (f["source_session_id"], f["source_sequence"], f["station"],
                 iso_local(f["observation_time"]), iso_local(f["forecast_time"]),
                 f["horizon_hours"], f["observed_pm25"], f["predicted_pm25"],
                 f["model_version"], now) for f in batch["forecasts"]])
            conn.executemany(ACTUAL_SQL, [
                (a["actual_pm25"], a["abs_error"], a["session_id"], a["sequence"], a["station"])
                for a in batch["actuals"]])
            conn.commit()
        finally:
            conn.close()
        self.saved_events += 1
        if self.retention_hours and self.saved_events % PRUNE_EVERY == 0:
            self.prune()

    def prune(self) -> None:
        """Xoá dữ liệu cũ hơn retention để không đầy Postgres free (1 GB)."""
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=self.retention_hours)
                  ).strftime(core.UTC_FORMAT)
        conn = core.connect()
        try:
            for table in ("observations", "forecasts"):
                conn.execute(f"DELETE FROM {table} WHERE created_at < ?", (cutoff,))
            conn.commit()
        finally:
            conn.close()

    def info(self) -> dict:
        return {"backend": core.describe(), "saved_events": self.saved_events,
                "errors": self.errors, "last_error": self.last_error,
                "retention_hours": self.retention_hours}


def seed_model_run(meta: dict, metrics: dict, conn=None) -> int | None:
    """Lưu bảng đánh giá mô hình vào model_runs/model_metrics (một lần cho mỗi model_version)."""
    own = conn is None
    conn = conn or core.connect()
    try:
        version = meta.get("model_version", "unknown")
        if conn.execute("SELECT 1 FROM model_runs WHERE model_version = ?", (version,)).fetchone():
            return None
        rng = lambda k: " → ".join(meta.get(k) or []) or None  # noqa: E731
        cur = conn.execute(
            "INSERT INTO model_runs (model_version, model_type, trained_at, train_range, test_range, "
            "n_features, joblib_mb, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (version, meta.get("model_type"), meta.get("trained_at"), rng("train_range"),
             rng("test_range"), meta.get("n_features"), meta.get("joblib_mb"), core.utc_now()))
        run_id = cur.lastrowid
        rows = [(run_id, split, model, m.get("mae"), m.get("rmse"), m.get("r2"))
                for split, models in (metrics.get("overall") or {}).items()
                for model, m in models.items()]
        conn.executemany("INSERT INTO model_metrics (run_id, split, model, mae, rmse, r2) "
                         "VALUES (?, ?, ?, ?, ?, ?)", rows)
        conn.commit()
        return run_id
    finally:
        if own:
            conn.close()


def seed_all(meta: dict, metrics: dict, log_fn=print) -> None:
    """Khởi tạo lần đầu: tài khoản admin (nếu có ADMIN_PASSWORD), bảng đánh giá mô hình."""
    from .auth import ensure_admins

    conn = core.connect()
    try:
        ensure_admins(conn, log_fn)
        run_id = seed_model_run(meta, metrics, conn)
        if run_id:
            log_fn(f"[seed] Đã lưu bảng đánh giá mô hình vào model_runs (#{run_id})")
    finally:
        conn.close()
