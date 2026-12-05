import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from forecast_app import config
from forecast_app.features import FEATURE_COLUMNS, MEASUREMENTS, add_features
from forecast_app.model_service import ModelService

pytestmark = pytest.mark.skipif(not config.MODEL_PATH.exists(), reason="chưa có artifacts/model.joblib")


def test_feature_columns_match_training():
    saved = json.loads(Path(config.FEATURE_COLUMNS_PATH).read_text(encoding="utf-8"))
    assert saved == FEATURE_COLUMNS


def test_load_model_and_predict_batch():
    svc = ModelService(config.MODEL_PATH, config.FEATURE_COLUMNS_PATH, config.METRICS_PATH,
                       config.MODEL_META_PATH)
    rng = np.random.default_rng(0)
    frames = []
    for st in ["Dongsi", "Wanliu", "Huairou"]:
        df = pd.DataFrame({c: rng.uniform(1, 80, 40) for c in MEASUREMENTS})
        df["station"], df["source_datetime"] = st, pd.date_range("2016-11-01", periods=40, freq="h")
        frames.append(add_features(df).dropna(subset=FEATURE_COLUMNS))
    batch = pd.concat(frames)
    out = svc.predict(batch)
    assert len(out) == len(batch) and all(v >= 0 and np.isfinite(v) for v in out)
    assert svc.info()["model_version"]
