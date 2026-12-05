"""Huấn luyện + so sánh baseline / RF / Voting / Stacking, rồi fit model cuối và lưu artifact.

Chạy từ gốc dự án:  PYTHONPATH=. python training/train_models.py [--profile deploy|slide-rf]
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from datetime import date
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    ExtraTreesRegressor,
    HistGradientBoostingRegressor,
    RandomForestRegressor,
    VotingRegressor,
)
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from forecast_app.ensemble import TimeSeriesStackingRegressor
from forecast_app.features import CATEGORICAL, FEATURE_COLUMNS, NUMERIC_FEATURES, TARGET
from training.evaluate import evaluate_all

TRAIN_END = pd.Timestamp("2015-12-31 23:00:00")
VALID_END = pd.Timestamp("2016-08-31 23:00:00")
ARTIFACTS = Path("artifacts")
WORK = Path("artifacts/_work")  # file trung gian (không commit)
N_JOBS = int(os.getenv("N_JOBS", "4"))

# Hyperparam: "slide-rf" đúng như slide (chỉ để đo kích thước/trade-off); "deploy" đã giảm.
PROFILES = {
    "slide-rf": dict(rf=dict(n_estimators=300, max_depth=24, min_samples_leaf=2, max_features=0.7),
                     et=dict(n_estimators=300, max_depth=24, min_samples_leaf=2),
                     hgb=dict(max_iter=300, learning_rate=0.05, max_leaf_nodes=31)),
    # "medium": đã thử, file 62 MB nhưng nạp vào RAM ~450 MB → quá nặng cho Render free (512 MB)
    "medium": dict(rf=dict(n_estimators=100, max_depth=16, min_samples_leaf=10, max_features=0.5),
                   et=dict(n_estimators=100, max_depth=16, min_samples_leaf=10),
                   hgb=dict(max_iter=300, learning_rate=0.05, max_leaf_nodes=31)),
    # "deploy": cỡ phù hợp RAM của Render free
    "deploy": dict(rf=dict(n_estimators=60, max_depth=14, min_samples_leaf=20, max_features=0.5),
                   et=dict(n_estimators=60, max_depth=14, min_samples_leaf=20),
                   hgb=dict(max_iter=300, learning_rate=0.05, max_leaf_nodes=31)),
}


def make_preprocessor() -> ColumnTransformer:
    return ColumnTransformer([
        ("station", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
        ("numeric", "passthrough", NUMERIC_FEATURES),
    ])


def make_models(hp: dict, stacking_splits: int = 3) -> dict[str, Pipeline]:
    def rf(): return RandomForestRegressor(n_jobs=N_JOBS, random_state=42, **hp["rf"])
    def et(): return ExtraTreesRegressor(n_jobs=N_JOBS, random_state=42, **hp["et"])
    def hgb(): return HistGradientBoostingRegressor(random_state=42, **hp["hgb"])
    base = lambda: [("rf", rf()), ("extra", et()), ("hgb", hgb())]
    return {
        "random_forest": Pipeline([("preprocessor", make_preprocessor()), ("model", rf())]),
        "voting": Pipeline([("preprocessor", make_preprocessor()), ("model", VotingRegressor(
            base(), weights=[0.4, 0.35, 0.25]))]),
        "stacking": Pipeline([("preprocessor", make_preprocessor()), ("model", TimeSeriesStackingRegressor(
            base(), final_estimator=Ridge(alpha=1.0), n_splits=stacking_splits))]),
    }


def split(data: pd.DataFrame):
    dt = data["source_datetime"]
    return data[dt <= TRAIN_END], data[(dt > TRAIN_END) & (dt <= VALID_END)], data[dt > VALID_END]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="deploy", choices=list(PROFILES))
    ap.add_argument("--only", nargs="*", help="chỉ chạy các model này (vd. random_forest)")
    ap.add_argument("--stacking-since", default="2015-01-01",
                    help="Stacking chỉ train từ mốc này (subset để tiết kiệm thời gian)")
    ap.add_argument("--deploy-model", default="voting")
    ap.add_argument("--reuse", action="store_true", help="dùng lại model đã fit trong artifacts/_work")
    ap.add_argument("--no-final", action="store_true", help="bỏ bước fit cuối + lưu artifact")
    args = ap.parse_args()
    hp = PROFILES[args.profile]
    WORK.mkdir(parents=True, exist_ok=True)

    data = pd.read_parquet("data/training_features.parquet")
    train, valid, test = split(data)
    print(f"train {len(train)}  valid {len(valid)}  test {len(test)}", flush=True)

    models = make_models(hp)
    if args.only:
        models = {k: v for k, v in models.items() if k in args.only}
    preds: dict[str, dict[str, np.ndarray]] = {}
    fit_info: dict[str, dict] = {}
    for name, pipe in models.items():
        tr = train[train["source_datetime"] >= args.stacking_since] if name == "stacking" else train
        f = WORK / f"{args.profile}_{name}.joblib"
        info_f = WORK / f"{args.profile}_{name}.info.json"
        if args.reuse and f.exists() and info_f.exists():
            pipe = joblib.load(f)
            fit_info[name] = json.loads(info_f.read_text())
        else:
            t0 = time.time()
            tr = tr.sort_values("source_datetime", kind="stable")  # stacking cần thứ tự thời gian
            pipe.fit(tr[FEATURE_COLUMNS], tr[TARGET])
            fit_s = time.time() - t0
            joblib.dump(pipe, f, compress=3)
            fit_info[name] = {"fit_seconds": round(fit_s, 1), "train_rows": len(tr),
                              "joblib_mb": round(f.stat().st_size / 1e6, 1)}
            info_f.write_text(json.dumps(fit_info[name]))
        print(name, fit_info[name], flush=True)
        preds[name] = {"valid": pipe.predict(valid[FEATURE_COLUMNS]).clip(min=0),
                       "test": pipe.predict(test[FEATURE_COLUMNS]).clip(min=0)}
        if name == "random_forest":
            imp = pipe.named_steps["model"].feature_importances_
            names = pipe.named_steps["preprocessor"].get_feature_names_out()
            pd.Series(imp, index=names).sort_values(ascending=False).to_csv(
                WORK / f"{args.profile}_rf_importance.csv")

    evaluate_all(args.profile, {"valid": valid, "test": test}, preds, fit_info, hp, WORK)
    if args.no_final:
        return

    # ---- Fit cuối trên train+valid và lưu artifact --------------------------------
    final = make_models(hp)[args.deploy_model]
    tv = pd.concat([train, valid], ignore_index=True)
    t0 = time.time()
    final.fit(tv[FEATURE_COLUMNS], tv[TARGET])
    ARTIFACTS.mkdir(exist_ok=True)
    out = ARTIFACTS / "model.joblib"
    joblib.dump(final, out, compress=3)
    (ARTIFACTS / "feature_columns.json").write_text(json.dumps(FEATURE_COLUMNS, indent=2), encoding="utf-8")
    metrics = json.loads((WORK / f"{args.profile}_metrics.json").read_text(encoding="utf-8"))
    (ARTIFACTS / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    meta = {
        "model_version": os.getenv("MODEL_VERSION", "rf-ensemble-v1"),
        "model_type": args.deploy_model,
        "profile": args.profile,
        "hyperparameters": hp,
        "horizon_hours": 1,
        "train_range": [str(tv["source_datetime"].min()), str(tv["source_datetime"].max())],
        "test_range": [str(test["source_datetime"].min()), str(test["source_datetime"].max())],
        "trained_on": "train+valid (2013-03-01 → 2016-08-31)",
        "trained_at": date.today().isoformat(),
        "fit_seconds": round(time.time() - t0, 1),
        "joblib_mb": round(out.stat().st_size / 1e6, 1),
        "sklearn_version": sklearn.__version__,
        "numpy_version": np.__version__,
        "pandas_version": pd.__version__,
        "python_version": platform.python_version(),
        "n_features": len(FEATURE_COLUMNS),
    }
    (ARTIFACTS / "model_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("Đã lưu artifact:", meta, file=sys.stderr)


if __name__ == "__main__":
    main()
