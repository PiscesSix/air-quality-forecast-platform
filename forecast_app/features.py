"""Feature engineering DÙNG CHUNG cho training (batch) và serving (realtime).

Chỉ có một hàm `add_features`; training gọi trên toàn bộ dữ liệu, serving gọi trên
cửa sổ buffer của từng trạm rồi lấy dòng cuối. Nhờ vậy feature không thể lệch nhau.
Mọi lag/rolling chỉ dùng quá khứ (shift trước khi rolling).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

POLLUTANTS = ["pm25", "pm10", "so2", "no2", "co", "o3"]
WEATHER = ["temperature", "pressure", "dew_point", "rain", "wind_speed"]
MEASUREMENTS = POLLUTANTS + WEATHER
LAGS = [1, 2, 3, 6, 12, 24]
WINDOWS = [3, 6, 12, 24]
MIN_POINTS = max(LAGS) + 1  # 25

TIME_FEATURES = ["hour_sin", "hour_cos", "dow_sin", "dow_cos", "month_sin", "month_cos"]
LAG_FEATURES = [f"pm25_lag_{lag}" for lag in LAGS]
ROLL_FEATURES = [f"pm25_roll_{stat}_{w}" for w in WINDOWS for stat in ("mean", "std")]
CATEGORICAL = ["station"]
NUMERIC_FEATURES = TIME_FEATURES + MEASUREMENTS + LAG_FEATURES + ROLL_FEATURES
FEATURE_COLUMNS = CATEGORICAL + NUMERIC_FEATURES
TARGET = "pm25_target"


def add_features(
    df: pd.DataFrame, horizon: int | None = None, ffill: bool = True
) -> pd.DataFrame:
    """Thêm feature cho `df` (cột station, source_datetime, MEASUREMENTS).

    - source_datetime phải là giờ địa phương, không tz.
    - horizon != None: thêm cột `pm25_target` = pm25 dịch -horizon (chỉ dùng khi train).
    Trả về DataFrame đã sort theo (station, source_datetime), index 0..n-1.
    """
    out = df.copy()
    out["source_datetime"] = pd.to_datetime(out["source_datetime"])
    out = out.sort_values(["station", "source_datetime"]).reset_index(drop=True)
    for col in MEASUREMENTS:
        out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")
    grouped = out.groupby("station", sort=False)
    if ffill:  # chỉ lấp từ quá khứ, theo từng trạm
        out[MEASUREMENTS] = grouped[MEASUREMENTS].ffill()
        grouped = out.groupby("station", sort=False)

    dt = out["source_datetime"].dt
    out["hour_sin"] = np.sin(2 * np.pi * dt.hour / 24)
    out["hour_cos"] = np.cos(2 * np.pi * dt.hour / 24)
    out["dow_sin"] = np.sin(2 * np.pi * dt.dayofweek / 7)
    out["dow_cos"] = np.cos(2 * np.pi * dt.dayofweek / 7)
    out["month_sin"] = np.sin(2 * np.pi * (dt.month - 1) / 12)
    out["month_cos"] = np.cos(2 * np.pi * (dt.month - 1) / 12)

    for lag in LAGS:
        out[f"pm25_lag_{lag}"] = grouped["pm25"].shift(lag)
    past = grouped["pm25"].shift(1)  # shift trước rồi mới rolling → không thấy pm25 hiện tại
    past_grouped = past.groupby(out["station"], sort=False)
    for w in WINDOWS:
        out[f"pm25_roll_mean_{w}"] = past_grouped.transform(lambda s, w=w: s.rolling(w).mean())
        out[f"pm25_roll_std_{w}"] = past_grouped.transform(lambda s, w=w: s.rolling(w).std())

    if horizon is not None:
        out[TARGET] = grouped["pm25"].shift(-horizon)
    return out


def build_latest_features(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Đường realtime: mỗi trạm một cửa sổ quan trắc → một dòng feature (dòng cuối).

    Trạm có < MIN_POINTS điểm hoặc feature còn NaN thì bị bỏ qua.
    """
    ready = [f for f in frames.values() if len(f) >= MIN_POINTS]
    if not ready:
        return pd.DataFrame(columns=["station", "source_datetime", *NUMERIC_FEATURES])
    feats = add_features(pd.concat(ready, ignore_index=True))
    latest = feats.groupby("station", sort=False).tail(1)
    latest = latest.dropna(subset=NUMERIC_FEATURES)
    return latest.reset_index(drop=True)
