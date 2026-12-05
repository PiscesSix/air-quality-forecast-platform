import numpy as np
import pandas as pd
import pytest

from forecast_app.features import (FEATURE_COLUMNS, LAGS, MEASUREMENTS, MIN_POINTS,
                                   NUMERIC_FEATURES, add_features, build_latest_features)

PARQUET = "data/observations.parquet"


def synthetic(n=60, station="A", seed=0):
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({c: rng.uniform(1, 100, n) for c in MEASUREMENTS})
    df["station"] = station
    df["source_datetime"] = pd.date_range("2014-05-01", periods=n, freq="h")
    return df


def test_feature_columns_complete():
    assert FEATURE_COLUMNS[0] == "station" and len(FEATURE_COLUMNS) == 1 + len(NUMERIC_FEATURES)
    assert len(set(FEATURE_COLUMNS)) == len(FEATURE_COLUMNS)


def test_lag_and_rolling_use_only_past():
    df = synthetic()
    out = add_features(df, horizon=1)
    i = 40
    for lag in LAGS:
        assert out.loc[i, f"pm25_lag_{lag}"] == df.loc[i - lag, "pm25"]
    past = df.loc[i - 6:i - 1, "pm25"]  # cửa sổ 6 giờ KHÔNG gồm giờ i
    assert out.loc[i, "pm25_roll_mean_6"] == pytest.approx(past.mean())
    assert out.loc[i, "pm25_roll_std_6"] == pytest.approx(past.std())
    assert out.loc[i, "pm25_target"] == df.loc[i + 1, "pm25"]


def test_features_do_not_change_when_future_changes():
    df = synthetic()
    base = add_features(df, horizon=1)
    changed = df.copy()
    changed.loc[41:, MEASUREMENTS] = 999.0  # đổi toàn bộ tương lai của i=40
    other = add_features(changed, horizon=1)
    cols = [c for c in NUMERIC_FEATURES]
    pd.testing.assert_series_equal(base.loc[40, cols], other.loc[40, cols])
    assert base.loc[40, "pm25_target"] != other.loc[40, "pm25_target"]


def test_rolling_does_not_cross_stations():
    a, b = synthetic(station="A"), synthetic(station="B", seed=1)
    both = add_features(pd.concat([a, b], ignore_index=True))
    alone = add_features(b)
    got = both[both.station == "B"].reset_index(drop=True)
    pd.testing.assert_frame_equal(got[NUMERIC_FEATURES], alone[NUMERIC_FEATURES])


def test_ffill_only_from_past():
    df = synthetic()
    df.loc[10, "pm25"] = np.nan
    out = add_features(df)
    assert out.loc[10, "pm25"] == df.loc[9, "pm25"]


@pytest.mark.skipif(not __import__("os").path.exists(PARQUET), reason="cần data/observations.parquet")
def test_feature_parity_batch_vs_realtime():
    """30 giờ của 1 trạm: feature theo đường batch (cả dataset) == đường realtime (cửa sổ)."""
    obs = pd.read_parquet(PARQUET)
    obs = obs[obs.station == "Dongsi"].sort_values("source_datetime").reset_index(drop=True)
    batch = add_features(obs)  # đường batch trên toàn bộ chuỗi
    start = 20000
    for end in range(start + 30, start + 40):  # nhiều điểm cắt
        window = obs.iloc[end - 30:end]  # 30 giờ (< 48 giờ buffer thật)
        live = build_latest_features({"Dongsi": window})
        assert len(live) == 1
        expected = batch.iloc[end - 1]
        np.testing.assert_allclose(live.loc[0, NUMERIC_FEATURES].astype(float).to_numpy(),
                                   expected[NUMERIC_FEATURES].astype(float).to_numpy(), rtol=1e-9)
        assert live.loc[0, "station"] == expected["station"]


def test_realtime_needs_min_points():
    df = synthetic(n=MIN_POINTS - 1)
    assert build_latest_features({"A": df}).empty
    assert len(build_latest_features({"A": synthetic(n=MIN_POINTS)})) == 1
