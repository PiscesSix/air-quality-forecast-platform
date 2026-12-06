"""Trang xem dữ liệu SQL (chỉ đọc), chỉ dành cho tài khoản trong SQL_VIEWER_USERS (mặc định: admin).

SQL tự do chạy một câu lệnh trong transaction chỉ-đọc (PostgreSQL) hoặc PRAGMA query_only (SQLite)
nên không ghi/xoá được gì. Cột password_hash không bao giờ trả về; mọi chuỗi bcrypt bị che.
"""
from __future__ import annotations

import re
import time
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import auth
from .core import DBError, PgConnection, describe, get_conn

router = APIRouter(prefix="/api/v1/sql", tags=["Dữ liệu SQL"])

MAX_ROWS = 500
TIMEOUT_MS = 5000
BCRYPT_RE = re.compile(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}")
LEADING_COMMENTS_RE = re.compile(r"^\s*(?:--[^\n]*\n\s*|/\*.*?\*/\s*)*", re.S)
HIDDEN_COLUMNS = {"password_hash"}


def sql_viewer(user: dict = Depends(auth.current_user)) -> dict:
    if user["username"].lower() not in auth.viewer_usernames():
        raise HTTPException(403, "Chỉ tài khoản quản trị mới được xem CSDL.")
    return user


class QueryIn(BaseModel):
    sql: str = Field(..., min_length=1, max_length=5000,
                     examples=["SELECT station, COUNT(*) FROM forecasts GROUP BY station"])


def _plain(value):
    if isinstance(value, str):
        return BCRYPT_RE.sub("•••• (bcrypt)", value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    return _plain(str(value))


def _result(cursor, rows) -> dict:
    columns = [c[0] for c in cursor.description]
    return {"columns": columns, "rows": [[_plain(row[i]) for i in range(len(columns))] for row in rows]}


def _tables(conn) -> list[str]:
    if isinstance(conn, PgConnection):
        sql = ("SELECT table_name FROM information_schema.tables "
               "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name")
    else:
        sql = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    return [r[0] for r in conn.execute(sql)]


def _checked_table(conn, name: str) -> str:
    if name not in _tables(conn):
        raise HTTPException(404, f"Không có bảng '{name}'")
    return '"' + name + '"'  # an toàn: tên nằm trong danh sách bảng thật


def _view_select(conn, quoted: str) -> tuple[str, list[str]]:
    columns = [c[0] for c in conn.execute(f"SELECT * FROM {quoted} LIMIT 0").description]
    shown = [c for c in columns if c not in HIDDEN_COLUMNS]
    order = '"id"' if "id" in columns else "1"
    cols = ", ".join('"' + c + '"' for c in shown)
    return f"SELECT {cols} FROM {quoted} ORDER BY {order} DESC", shown


@router.get("/tables")
def list_tables(user: dict = Depends(sql_viewer), conn=Depends(get_conn)):
    tables = []
    for name in _tables(conn):
        quoted = _checked_table(conn, name)
        count = conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
        tables.append({"name": name, "rows": count, "columns": _view_select(conn, quoted)[1]})
    return {"database": describe(), "tables": tables}


@router.get("/tables/{name}")
def read_table(name: str, limit: int = Query(50, ge=1, le=MAX_ROWS), offset: int = Query(0, ge=0),
               user: dict = Depends(sql_viewer), conn=Depends(get_conn)):
    quoted = _checked_table(conn, name)
    total = conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
    select, _ = _view_select(conn, quoted)
    cur = conn.execute(f"{select} LIMIT ? OFFSET ?", (limit, offset))
    return {"table": name, "total": total, "limit": limit, "offset": offset,
            **_result(cur, cur.fetchall())}


def _run_read_only(conn, text: str):
    if isinstance(conn, PgConnection):
        raw = conn.raw
        raw.execute("SET TRANSACTION READ ONLY")
        raw.execute(f"SET LOCAL statement_timeout = {TIMEOUT_MS}")
        # prepared statement chỉ chứa đúng một câu lệnh, "; COMMIT; DROP ..." không chen vào được
        cur = raw.execute(text, prepare=True)
    else:
        conn.execute("PRAGMA query_only = ON")
        cur = conn.execute(text)  # sqlite3 từ chối nhiều câu lệnh
    if cur.description is None:
        return cur, [], False
    rows = cur.fetchmany(MAX_ROWS + 1)
    return cur, rows[:MAX_ROWS], len(rows) > MAX_ROWS


def _error_message(exc: Exception) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
    if "read-only" in text or "readonly" in text:
        return "Trang này chỉ đọc: không chạy được INSERT/UPDATE/DELETE/CREATE/DROP."
    if "one statement" in text or "multiple commands" in text or "multiple statements" in text:
        return "Mỗi lần chỉ chạy một câu lệnh."
    if "statement timeout" in text:
        return f"Câu lệnh chạy quá {TIMEOUT_MS // 1000} giây nên đã bị dừng."
    return f"Lỗi SQL: {text}"


@router.post("/query")
def run_query(body: QueryIn, user: dict = Depends(sql_viewer), conn=Depends(get_conn)):
    """Chạy một câu SELECT / WITH chỉ đọc; tối đa 500 dòng."""
    text = body.sql.strip().rstrip(";").strip()
    first = LEADING_COMMENTS_RE.sub("", text).split(None, 1)
    if not first or first[0].lower() not in {"select", "with"}:
        raise HTTPException(400, "Chỉ cho phép câu lệnh đọc dữ liệu (SELECT hoặc WITH).")
    if ";" in text:
        raise HTTPException(400, "Mỗi lần chỉ chạy một câu lệnh (không dùng dấu ; ở giữa).")
    if "password_hash" in text.lower():
        raise HTTPException(400, "Không được truy vấn cột password_hash.")
    started = time.perf_counter()
    try:
        cur, rows, truncated = _run_read_only(conn, text)
    except DBError as exc:
        raise HTTPException(400, _error_message(exc))
    elapsed = round((time.perf_counter() - started) * 1000, 2)
    if cur.description is None:
        return {"columns": [], "rows": [], "truncated": False, "elapsed_ms": elapsed}
    return {**_result(cur, rows), "truncated": truncated, "elapsed_ms": elapsed}
