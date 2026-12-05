"""Nạp model đã train và dự báo. Chỉ nạp artifact do chính nhóm train (joblib = pickle)."""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import pandas as pd


def _single_thread(obj, _seen=None) -> None:
    """Dự báo 12 dòng/lần: chạy 1 luồng nhanh hơn nhiều so với n_jobs=-1 lúc train
    (đo: ~2000 ms → ~150 ms) và không phát sinh thêm RAM cho thread pool."""
    seen = _seen if _seen is not None else set()
    if id(obj) in seen:
        return
    seen.add(id(obj))
    if hasattr(obj, "n_jobs"):
        obj.n_jobs = 1
    for attr in ("steps", "estimators_", "estimators", "named_estimators_"):
        val = getattr(obj, attr, None)
        if isinstance(val, dict):
            val = val.values()
        for item in val or []:
            _single_thread(item[1] if isinstance(item, tuple) else item, seen)


class ModelService:
    def __init__(self, model_path: Path, feature_path: Path, metrics_path: Path | None = None,
                 meta_path: Path | None = None, version: str = "rf-ensemble-v1"):
        self.version = version
        self.model = joblib.load(model_path)
        _single_thread(self.model)
        self.feature_columns: list[str] = json.loads(Path(feature_path).read_text(encoding="utf-8"))
        self.metrics = self._read_json(metrics_path)
        self.meta = self._read_json(meta_path)

    @staticmethod
    def _read_json(path: Path | None) -> dict:
        if path and Path(path).exists():
            return json.loads(Path(path).read_text(encoding="utf-8"))
        return {}

    def predict(self, feature_rows) -> list[float]:
        frame = pd.DataFrame(feature_rows)[self.feature_columns]
        return self.model.predict(frame).clip(min=0).tolist()

    def info(self) -> dict:
        test = self.metrics.get("overall", {}).get("test", {})
        deployed = self.meta.get("model_type", "voting")
        return {
            "model_version": self.version,
            "model_type": deployed,
            "feature_columns": self.feature_columns,
            "meta": self.meta,
            "test_metrics": test.get(deployed),
            "baseline_metrics": {k: test.get(k) for k in ("baseline_lag1", "persistence")},
            "all_test_metrics": test,
        }
