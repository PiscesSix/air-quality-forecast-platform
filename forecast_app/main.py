"""FastAPI: Forecast API + Dashboard (cùng một web service)."""
from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import config
from .consumer import consume_forever
from .db import core as dbcore
from .db.api import router as db_router
from .db.store import DbSink, seed_all
from .features import MIN_POINTS
from .model_service import ModelService
from .schemas import (ForecastResponse, HealthResponse, ObservationResponse,
                      StationForecastResponse)
from .state import RealtimeState

logging.basicConfig(level=logging.INFO)
PKG = config.BASE_DIR / "forecast_app"
STATIONS = ["Aotizhongxin", "Changping", "Dingling", "Dongsi", "Guanyuan", "Gucheng",
            "Huairou", "Nongzhanguan", "Shunyi", "Tiantan", "Wanliu", "Wanshouxigong"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    model = None
    try:
        model = ModelService(config.MODEL_PATH, config.FEATURE_COLUMNS_PATH, config.METRICS_PATH,
                             config.MODEL_META_PATH, config.MODEL_VERSION)
    except Exception:  # noqa: BLE001
        logging.exception("Không nạp được model — /health sẽ báo model_loaded=false")
    app.state.model = model
    sink = None
    app.state.db_ok = False
    if config.DB_ENABLED:
        try:  # migration + seed chạy một lần lúc khởi động; DB hỏng thì service vẫn chạy (không lưu)
            await asyncio.to_thread(
                seed_all, model.meta if model else {}, model.metrics if model else {})
            sink = DbSink()
            app.state.db_ok = True
        except Exception:  # noqa: BLE001
            logging.exception("Không kết nối được database — chạy không lưu trữ")
    app.state.sink = sink
    app.state.state = RealtimeState(model, config.BUFFER_HOURS, config.FORECAST_HORIZON,
                                    config.MODEL_VERSION, config.HISTORY_LIMIT, sink=sink)
    app.state.consumer_task = None
    if model is not None and os.getenv("DISABLE_CONSUMER") != "1":
        app.state.consumer_task = asyncio.create_task(consume_forever(app.state.state))
    yield
    if app.state.consumer_task:
        app.state.consumer_task.cancel()
        try:
            await app.state.consumer_task
        except asyncio.CancelledError:
            pass
    dbcore.close_pools()


app = FastAPI(title="Air Quality Forecast Service", version="1.0.0", lifespan=lifespan)
class WebStaticFiles(StaticFiles):
    """StaticFiles với `Cache-Control: no-cache` để deploy mới có hiệu lực ngay ở lần tải sau
    (vẫn cache được: mỗi lần chỉ kiểm tra ETag, file không đổi thì trả 304)."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/static", WebStaticFiles(directory=PKG / "static"), name="static")
templates = Jinja2Templates(directory=PKG / "templates")
app.include_router(db_router)


@app.get("/", include_in_schema=False, response_class=HTMLResponse)
def dashboard(request: Request):
    return templates.TemplateResponse(request=request, name="dashboard.html",
                                      context={"stations": STATIONS})


@app.get("/health", response_model=HealthResponse)
def health(request: Request):
    st: RealtimeState = request.app.state.state
    return HealthResponse(
        status="ok", model_loaded=request.app.state.model is not None,
        consumer_connected=st.connected, source_session_id=st.session_id,
        last_sequence=st.last_sequence, buffer_ready_stations=st.buffer_ready_stations(),
        latest_forecast_at=st.latest_forecast_at,
        database=dbcore.describe() if config.DB_ENABLED else None,
        database_ok=bool(request.app.state.db_ok))


@app.get("/api/v1/model")
def model_info(request: Request):
    model = request.app.state.model
    if model is None:
        raise HTTPException(503, "Model chưa được nạp")
    return model.info()


@app.get("/api/v1/metrics")
def metrics(request: Request):
    """Toàn bộ metrics.json (overall + by_station, valid + test) cho trang So sánh mô hình."""
    model = request.app.state.model
    if model is None or not model.metrics:
        raise HTTPException(503, "Chưa có metrics")
    return model.metrics


@app.get("/api/v1/forecasts/latest", response_model=ForecastResponse)
def latest_forecasts(request: Request):
    st: RealtimeState = request.app.state.state
    items = st.latest_forecasts()
    return ForecastResponse(generated_at=_now(), status=st.overall_status(),
                            count=len(items), forecasts=items)


@app.get("/api/v1/forecasts/{station}", response_model=StationForecastResponse)
def station_forecasts(station: str, request: Request, limit: int = 120):
    st: RealtimeState = request.app.state.state
    if station not in STATIONS:
        raise HTTPException(404, f"Không có trạm '{station}'")
    history = st.station_history(station)[-max(1, min(limit, 1000)):]
    return StationForecastResponse(
        generated_at=_now(), station=station, status=st.station_state(station),
        buffer_points=st.station_buffer_points(station), required_points=MIN_POINTS,
        recent_mae=st.recent_mae(station), latest=history[-1] if history else None,
        history=history)


@app.get("/api/v1/observations/latest", response_model=ObservationResponse)
def latest_observations(request: Request):
    st: RealtimeState = request.app.state.state
    rows = st.latest_observations()
    return ObservationResponse(generated_at=_now(), source_session_id=st.session_id,
                               source_sequence=st.last_sequence, count=len(rows),
                               observations=rows)


@app.get("/api/v1/status")
def status(request: Request):
    out = request.app.state.state.status()
    sink = request.app.state.sink
    out["database"] = sink.info() if sink else {"backend": None, "enabled": config.DB_ENABLED}
    return out
