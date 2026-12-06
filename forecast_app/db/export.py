"""Xuất Excel (openpyxl): lịch sử dự báo đã lưu + tóm tắt theo trạm. Cần đăng nhập."""
from __future__ import annotations

import io
from datetime import date, datetime

from fastapi import APIRouter, Depends, Query, Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import auth
from .core import get_conn, local_tz
from .history import forecast_filter

router = APIRouter(prefix="/api/v1/export", tags=["Xuất Excel"])

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="186C56")
MAX_EXPORT_ROWS = 50000


def _sheet(ws, headers: list[str], rows: list[list]) -> None:
    ws.append(headers)
    for cell in ws[1]:
        cell.font, cell.fill = HEADER_FONT, HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for row in rows:
        ws.append(row)
    ws.freeze_panes = "A2"
    for i, column in enumerate(ws.iter_cols(min_row=1, max_row=min(ws.max_row, 200)), start=1):
        width = max(len(str(c.value)) if c.value is not None else 0 for c in column)
        ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 8), 40)


def forecasts_workbook(rows: list, summary: list, username: str, filters: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Dự báo đã lưu"
    _sheet(ws, ["ID", "Trạm", "Thời điểm quan trắc", "Thời điểm dự báo", "PM2.5 quan trắc",
                "PM2.5 dự báo", "PM2.5 thực tế", "Sai số tuyệt đối", "Model", "Ghi lúc (UTC)"],
           [[r["id"], r["station"], r["observation_time"], r["forecast_time"], r["observed_pm25"],
             round(r["predicted_pm25"], 3), r["actual_pm25"],
             round(r["abs_error"], 3) if r["abs_error"] is not None else None,
             r["model_version"], r["created_at"]] for r in rows])
    st = wb.create_sheet("Theo trạm")
    _sheet(st, ["Trạm", "Số dự báo đã chấm", "MAE"],
           [[s["station"], s["n"], round(s["mae"], 3)] for s in summary])
    info = wb.create_sheet("Bộ lọc")
    _sheet(info, ["Thông tin", "Giá trị"], [
        ["Người dùng", username],
        ["Xuất lúc", datetime.now(local_tz()).strftime("%Y-%m-%d %H:%M:%S")],
        ["Trạm", filters.get("station") or "Tất cả"],
        ["Chỉ dự báo đã có quan trắc thật", "Có" if filters.get("scored_only") else "Không"],
        ["Từ ngày", filters.get("date_from") or "—"], ["Đến ngày", filters.get("date_to") or "—"],
        ["Số dòng", len(rows)]])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@router.get("/forecasts.xlsx")
def export_forecasts(station: str | None = None, scored_only: bool = False,
                     date_from: date | None = None, date_to: date | None = None,
                     user: dict = Depends(auth.current_user), conn=Depends(get_conn)):
    where, args = forecast_filter(station, scored_only, date_from, date_to)
    rows = conn.execute(f"SELECT * FROM forecasts WHERE {where} ORDER BY created_at DESC, id DESC "
                        "LIMIT ?", [*args, MAX_EXPORT_ROWS]).fetchall()
    summary = conn.execute(
        f"SELECT station, COUNT(*) AS n, AVG(abs_error) AS mae FROM forecasts WHERE {where} "
        "AND actual_pm25 IS NOT NULL GROUP BY station ORDER BY station", args).fetchall()
    data = forecasts_workbook(rows, summary, user["username"], {
        "station": station, "scored_only": scored_only,
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None})
    name = f"du_bao_{datetime.now(local_tz()):%Y%m%d_%H%M%S}.xlsx"
    return Response(data, media_type=XLSX_MIME,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
