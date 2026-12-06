from datetime import datetime

from pydantic import BaseModel


class ForecastRecord(BaseModel):
    station: str
    observation_time: datetime
    forecast_time: datetime
    observed_pm25: float | None
    predicted_pm25: float
    horizon_hours: int
    model_version: str
    source_session_id: str
    source_sequence: int
    actual_pm25: float | None = None  # quan trắc thật của forecast_time (khi đã tới)
    abs_error: float | None = None


class ForecastResponse(BaseModel):
    generated_at: datetime
    status: str  # warming_up | ready
    count: int
    forecasts: list[ForecastRecord]


class StationForecastResponse(BaseModel):
    generated_at: datetime
    station: str
    status: str  # warming_up | insufficient_data | ready
    buffer_points: int
    required_points: int
    recent_mae: float | None
    latest: ForecastRecord | None
    history: list[ForecastRecord]


class ObservationRow(BaseModel):
    station: str
    source_datetime: datetime
    pm25: float | None = None
    pm10: float | None = None
    so2: float | None = None
    no2: float | None = None
    co: float | None = None
    o3: float | None = None
    temperature: float | None = None
    pressure: float | None = None
    dew_point: float | None = None
    rain: float | None = None
    wind_direction: str | None = None
    wind_speed: float | None = None


class ObservationResponse(BaseModel):
    generated_at: datetime
    source_session_id: str | None
    source_sequence: int
    count: int
    observations: list[ObservationRow]


class HealthResponse(BaseModel):
    status: str
    model_loaded: bool
    consumer_connected: bool
    source_session_id: str | None
    last_sequence: int
    buffer_ready_stations: int
    latest_forecast_at: datetime | None
    database: str | None = None  # backend đang dùng, vd sqlite/app.db | postgresql/forecast
    database_ok: bool = False
