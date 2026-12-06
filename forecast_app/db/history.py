"""Đọc dữ liệu đã lưu: lịch sử dự báo (kèm sai số thực tế), tóm tắt, bảng đánh giá mô hình."""
from __future__ import annotations

import math
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from .core import date_bounds, describe, get_conn

router = APIRouter(prefix="/api/v1/db", tags=["Dữ liệu đã lưu"])


def forecast_filter(station: str | None, scored_only: bool, date_from: date | None,
                    date_to: date | None) -> tuple[str, list]:
    """WHERE + tham số: theo trạm, đã có quan trắc thật, và ngày (giờ local) lúc ghi."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "Ngày bắt đầu phải trước ngày kết thúc")
    where, args = ["1 = 1"], []
    if station:
        where.append("station = ?")
        args.append(station)
    if scored_only:
        where.append("actual_pm25 IS NOT NULL")
    start, end = date_bounds(date_from, date_to)
    if start:
        where.append("created_at >= ?")
        args.append(start)
    if end:
        where.append("created_at < ?")
        args.append(end)
    return " AND ".join(where), args


@router.get("/forecasts")
def list_forecasts(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200),
                   station: str | None = None, scored_only: bool = False,
                   date_from: date | None = None, date_to: date | None = None,
                   conn=Depends(get_conn)):
    """Dự báo đã lưu, mới nhất trước."""
    where, args = forecast_filter(station, scored_only, date_from, date_to)
    total = conn.execute(f"SELECT COUNT(*) FROM forecasts WHERE {where}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM forecasts WHERE {where} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        [*args, page_size, (page - 1) * page_size]).fetchall()
    return {"items": [dict(r) for r in rows], "total": total, "page": page,
            "page_size": page_size, "pages": max(1, math.ceil(total / page_size))}


@router.get("/summary")
def summary(conn=Depends(get_conn)):
    """Số bản ghi và MAE/RMSE theo trạm tính trên các dự báo đã có quan trắc thật."""
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("observations", "forecasts", "users", "model_runs")}
    scored = conn.execute("SELECT COUNT(*) FROM forecasts WHERE actual_pm25 IS NOT NULL").fetchone()[0]
    by_station = [
        {"station": r["station"], "n": r["n"], "mae": r["mae"],
         "rmse": math.sqrt(r["mse"]) if r["mse"] is not None else None}
        for r in conn.execute(
            "SELECT station, COUNT(*) AS n, AVG(abs_error) AS mae, "
            "AVG(abs_error * abs_error) AS mse FROM forecasts "
            "WHERE actual_pm25 IS NOT NULL GROUP BY station ORDER BY station")]
    overall = conn.execute("SELECT AVG(abs_error), AVG(abs_error * abs_error) FROM forecasts "
                           "WHERE actual_pm25 IS NOT NULL").fetchone()
    span = conn.execute("SELECT MIN(created_at), MAX(created_at) FROM forecasts").fetchone()
    return {"database": describe(), "counts": counts, "scored_forecasts": scored,
            "overall_mae": overall[0],
            "overall_rmse": math.sqrt(overall[1]) if overall[1] is not None else None,
            "first_saved_at": span[0], "last_saved_at": span[1], "by_station": by_station}


@router.get("/model-runs")
def model_runs(conn=Depends(get_conn)):
    out = []
    for run in conn.execute("SELECT * FROM model_runs ORDER BY id DESC").fetchall():
        metrics = conn.execute("SELECT split, model, mae, rmse, r2 FROM model_metrics "
                               "WHERE run_id = ? ORDER BY id", (run["id"],)).fetchall()
        out.append({**dict(run), "metrics": [dict(m) for m in metrics]})
    return {"runs": out}


HIST_BINS = [-60, -40, -30, -20, -10, -5, 0, 5, 10, 20, 30, 40, 60]
ANALYSIS_ROWS = 20000


@router.get("/analysis")
def analysis(station: str | None = None, conn=Depends(get_conn)):
    """Phân tích sai số trên các dự báo đã có quan trắc thật: phân bố sai số (thật − dự báo),
    điểm thật–dự báo (mẫu ≤ 400 điểm), MAE theo giờ trong ngày và độ lệch trung bình (bias)."""
    where, args = ["actual_pm25 IS NOT NULL"], []
    if station:
        where.append("station = ?")
        args.append(station)
    rows = conn.execute(
        "SELECT station, forecast_time, predicted_pm25, actual_pm25 FROM forecasts WHERE "
        + " AND ".join(where) + " ORDER BY id DESC LIMIT ?", [*args, ANALYSIS_ROWS]).fetchall()
    errors = [r["actual_pm25"] - r["predicted_pm25"] for r in rows]
    edges = HIST_BINS
    counts = [0] * (len(edges) + 1)  # < edges[0], [edges[i-1], edges[i]), >= edges[-1]
    for e in errors:
        i = 0
        while i < len(edges) and e >= edges[i]:
            i += 1
        counts[i] += 1
    labels = ([f"< {edges[0]}"] + [f"{edges[i]} … {edges[i + 1]}" for i in range(len(edges) - 1)]
              + [f"≥ {edges[-1]}"])
    step = max(1, len(rows) // 400)
    scatter = [{"x": r["actual_pm25"], "y": r["predicted_pm25"]} for r in rows[::step]]
    by_hour: dict[int, list[float]] = {}
    for r in rows:
        try:
            hour = int(str(r["forecast_time"])[11:13])
        except ValueError:
            continue
        by_hour.setdefault(hour, []).append(abs(r["actual_pm25"] - r["predicted_pm25"]))
    n = len(errors)
    return {
        "station": station, "n": n,
        "bias": sum(errors) / n if n else None,
        "mae": sum(abs(e) for e in errors) / n if n else None,
        "histogram": {"labels": labels, "counts": counts},
        "scatter": scatter,
        "mae_by_hour": [{"hour": h, "mae": sum(v) / len(v), "n": len(v)} for h, v in sorted(by_hour.items())],
    }
