-- 001 (SQLite): users, observations, forecasts, model_runs.
-- Thời gian lưu dạng text ISO 8601; created_at luôn là UTC có hậu tố Z.

CREATE TABLE users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL
);

CREATE TABLE observations (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT    NOT NULL,
    sequence        INTEGER NOT NULL,
    station         TEXT    NOT NULL,
    source_datetime TEXT    NOT NULL,
    pm25 REAL, pm10 REAL, so2 REAL, no2 REAL, co REAL, o3 REAL,
    temperature REAL, pressure REAL, dew_point REAL, rain REAL, wind_speed REAL,
    wind_direction  TEXT,
    created_at      TEXT    NOT NULL,
    UNIQUE (session_id, sequence, station)
);
CREATE INDEX idx_observations_station_time ON observations (station, source_datetime);

CREATE TABLE forecasts (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id       TEXT    NOT NULL,
    sequence         INTEGER NOT NULL,
    station          TEXT    NOT NULL,
    observation_time TEXT    NOT NULL,
    forecast_time    TEXT    NOT NULL,
    horizon_hours    INTEGER NOT NULL,
    observed_pm25    REAL,
    predicted_pm25   REAL    NOT NULL,
    actual_pm25      REAL,
    abs_error        REAL,
    model_version    TEXT    NOT NULL,
    created_at       TEXT    NOT NULL,
    UNIQUE (session_id, sequence, station, horizon_hours)
);
CREATE INDEX idx_forecasts_station_time ON forecasts (station, forecast_time);

CREATE TABLE model_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    model_version TEXT NOT NULL,
    model_type    TEXT,
    trained_at    TEXT,
    train_range   TEXT,
    test_range    TEXT,
    n_features    INTEGER,
    joblib_mb     REAL,
    created_at    TEXT NOT NULL
);

CREATE TABLE model_metrics (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id  INTEGER NOT NULL REFERENCES model_runs(id) ON DELETE CASCADE,
    split   TEXT NOT NULL,
    model   TEXT NOT NULL,
    mae     REAL,
    rmse    REAL,
    r2      REAL
);
CREATE INDEX idx_model_metrics_run ON model_metrics (run_id);
