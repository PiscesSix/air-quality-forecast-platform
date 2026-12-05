"""Metric (MAE/RMSE/R²) tổng thể + theo trạm, bảng markdown và biểu đồ."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from forecast_app.features import TARGET


def score(y, p) -> dict:
    return {"mae": float(mean_absolute_error(y, p)),
            "rmse": float(mean_squared_error(y, p) ** 0.5),
            "r2": float(r2_score(y, p))}


def evaluate_all(profile, sets: dict, preds: dict, fit_info: dict, hp: dict, work: Path) -> dict:
    """sets: {'valid': df, 'test': df}; preds: {model: {'valid': arr, 'test': arr}}."""
    all_preds = {}
    for split_name, df in sets.items():
        all_preds[split_name] = {
            # baseline theo slide: pm25_lag_1 ; persistence: pm25 tại t (baseline mạnh hơn)
            "baseline_lag1": df["pm25_lag_1"].to_numpy(),
            "persistence": df["pm25"].to_numpy(),
            **{m: p[split_name] for m, p in preds.items()},
        }
    result = {"profile": profile, "hyperparameters": hp, "fit_info": fit_info, "overall": {}, "by_station": {}}
    for split_name, df in sets.items():
        y = df[TARGET].to_numpy()
        result["overall"][split_name] = {m: score(y, p) for m, p in all_preds[split_name].items()}
        result["by_station"][split_name] = {}
        for m, p in all_preds[split_name].items():
            result["by_station"][split_name][m] = {
                st: score(y[idx], p[idx])
                for st, idx in df.reset_index(drop=True).groupby("station").indices.items()}
    (work / f"{profile}_metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    # dự báo test để vẽ biểu đồ
    t = sets["test"].reset_index(drop=True)[["station", "source_datetime", TARGET]].copy()
    for m, p in all_preds["test"].items():
        t[m] = p
    t.to_parquet(work / f"{profile}_test_predictions.parquet", index=False)
    return result


def make_report(profile: str, work: Path, docs: Path, deployed: str = "voting") -> None:
    """Tạo docs/results.md và docs/figures/*.png từ file trung gian."""
    res = json.loads((work / f"{profile}_metrics.json").read_text(encoding="utf-8"))
    figs = docs / "figures"
    figs.mkdir(parents=True, exist_ok=True)
    names = {"baseline_lag1": "Baseline (pm25_lag_1)", "persistence": "Persistence (pm25 tại t)",
             "random_forest": "Random Forest", "voting": "Voting", "stacking": "Stacking"}
    lines = [f"# Kết quả mô hình (profile `{profile}`)\n",
             "PM2.5 dự báo 1 giờ tới, đơn vị µg/m³. Fit trên **train** (2013-03 → 2015-12), "
             "đánh giá trên valid (2016-01 → 2016-08) và test (2016-09 → 2017-02).\n"]
    for sp in ("valid", "test"):
        lines += [f"\n## Tổng thể — {sp}\n", "| Model | MAE | RMSE | R² |", "|---|---|---|---|"]
        for m, s in res["overall"][sp].items():
            lines.append(f"| {names.get(m, m)} | {s['mae']:.2f} | {s['rmse']:.2f} | {s['r2']:.3f} |")
    lines += ["\n## Thời gian fit và kích thước file (fit trên train)\n",
              "| Model | Số dòng train | Thời gian fit (s) | joblib (MB, compress=3) |", "|---|---|---|---|"]
    for m, i in res["fit_info"].items():
        lines.append(f"| {names.get(m, m)} | {i['train_rows']} | {i['fit_seconds']} | {i['joblib_mb']} |")
    models = [m for m in res["overall"]["test"] if m not in ("baseline_lag1", "persistence")]
    for sp in ("test",):
        lines += [f"\n## MAE theo trạm — {sp}\n", "| Trạm | " + " | ".join(names[m] for m in
                  ["persistence", *models]) + " |", "|---|" + "---|" * (len(models) + 1)]
        for st in sorted(res["by_station"][sp]["persistence"]):
            row = [res["by_station"][sp][m][st]["mae"] for m in ["persistence", *models]]
            lines.append(f"| {st} | " + " | ".join(f"{v:.2f}" for v in row) + " |")
    (docs / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # --- biểu đồ ---
    colors = {"baseline_lag1": "#9aa5b1", "persistence": "#c0c7d0", "random_forest": "#2f80ed",
              "voting": "#27ae60", "stacking": "#f2994a"}
    order = [m for m in names if m in res["overall"]["test"]]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    w = 0.38
    x = np.arange(len(order))
    for i, sp in enumerate(("valid", "test")):
        vals = [res["overall"][sp][m]["mae"] for m in order]
        bars = ax.bar(x + (i - 0.5) * w, vals, w, label=sp, color=["#2f80ed", "#27ae60"][i], alpha=0.9)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 0.15, f"{v:.1f}", ha="center", fontsize=8)
    ax.set_xticks(x, [names[m].replace(" (", "\n(") for m in order], fontsize=8)
    ax.set_ylabel("MAE (µg/m³) — thấp hơn là tốt hơn"); ax.set_title("So sánh mô hình: MAE dự báo PM2.5 +1h")
    ax.legend(); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(figs / "model_comparison.png", dpi=160); plt.close(fig)

    st_mae = pd.DataFrame({m: {st: v["mae"] for st, v in res["by_station"]["test"][m].items()}
                           for m in ["persistence", deployed]}).sort_values(deployed)
    fig, ax = plt.subplots(figsize=(8, 4.2))
    st_mae.plot.barh(ax=ax, color=[colors["persistence"], colors[deployed]])
    ax.set_xlabel("MAE test (µg/m³)"); ax.set_title(f"MAE theo trạm — {names[deployed]} vs persistence")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(figs / "mae_by_station.png", dpi=160); plt.close(fig)

    imp_path = work / f"{profile}_rf_importance.csv"
    if imp_path.exists():
        imp = pd.read_csv(imp_path, index_col=0).iloc[:, 0]
        imp.index = [i.split("__", 1)[-1] for i in imp.index]
        top = imp.head(12)[::-1]
        fig, ax = plt.subplots(figsize=(7, 4.2))
        ax.barh(top.index, top.values, color="#2f80ed")
        ax.set_title("Feature importance — Random Forest (top 12)")
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout(); fig.savefig(figs / "feature_importance.png", dpi=160); plt.close(fig)

    p = pd.read_parquet(work / f"{profile}_test_predictions.parquet")
    one = p[p.station == "Dongsi"].sort_values("source_datetime").iloc[24 * 30: 24 * 37]
    fig, ax = plt.subplots(figsize=(9, 3.8))
    ax.plot(one.source_datetime, one[TARGET], label="Thực tế", color="#333", lw=1.6)
    ax.plot(one.source_datetime, one[deployed], label=f"Dự báo ({names[deployed]})", color="#27ae60", lw=1.6)
    ax.set_ylabel("PM2.5 (µg/m³)"); ax.set_title("Thực tế vs dự báo +1h — trạm Dongsi, 1 tuần trong tập test")
    ax.legend(); ax.spines[["top", "right"]].set_visible(False)
    fig.autofmt_xdate(); fig.tight_layout(); fig.savefig(figs / "actual_vs_predicted.png", dpi=160); plt.close(fig)


if __name__ == "__main__":
    import sys
    make_report(sys.argv[1] if len(sys.argv) > 1 else "deploy", Path("artifacts/_work"), Path("docs"),
                sys.argv[2] if len(sys.argv) > 2 else "voting")
