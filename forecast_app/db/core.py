"""Kết nối database + migration đánh số.

Backend: SQLite (DB_PATH) mặc định; PostgreSQL khi đặt DATABASE_URL (Render Postgres).
Kết nối PostgreSQL được bọc lại để code còn lại dùng cùng API kiểu sqlite3: placeholder '?',
đọc row theo chỉ số hoặc tên cột, `cursor.lastrowid` sau INSERT.

Mỗi file trong migrations/ (PostgreSQL: migrations/postgres/) chạy đúng một lần theo thứ tự
tên và được ghi vào bảng schema_migrations. Đổi schema = thêm file mới cho cả hai backend,
không sửa file cũ nên dữ liệu cũ không bao giờ bị xoá.
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import config

try:
    import psycopg
    from psycopg.conninfo import conninfo_to_dict
    from psycopg_pool import ConnectionPool
except ImportError:  # bản cài chỉ có SQLite
    psycopg = None

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
PG_MIGRATIONS_DIR = MIGRATIONS_DIR / "postgres"
_migrated: set[str] = set()
_pools: dict[str, "ConnectionPool"] = {}
_lock = threading.Lock()

IntegrityError: tuple[type[Exception], ...] = (sqlite3.IntegrityError,) + (
    (psycopg.IntegrityError,) if psycopg else ())
DBError: tuple[type[Exception], ...] = (sqlite3.Error,) + ((psycopg.Error,) if psycopg else ())

UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime(UTC_FORMAT)


def local_tz() -> timezone:
    return timezone(timedelta(hours=config.APP_TZ_OFFSET_HOURS))


def describe() -> str:
    """Backend hiển thị ở /health, không lộ host hay mật khẩu."""
    url = config.database_url()
    if url:
        return f"postgresql/{conninfo_to_dict(url).get('dbname', '')}"
    return f"sqlite/{config.db_path().name}"


# ----------------------------------------------------------------- SQLite
def _migrate_sqlite(conn: sqlite3.Connection) -> list[str]:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations "
                 "(version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    done = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    applied = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.stem in done:
            continue
        conn.executescript(path.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                     (path.stem, utc_now()))
        conn.commit()
        applied.append(path.stem)
    return applied


class SqliteConnection:
    """sqlite3.Connection + executemany/close giống PgConnection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.raw = conn

    def execute(self, sql, params=()):
        return self.raw.execute(sql, params)

    def executemany(self, sql, seq):
        return self.raw.executemany(sql, seq)

    def commit(self):
        self.raw.commit()

    def close(self):
        self.raw.close()


def _connect_sqlite() -> SqliteConnection:
    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    key = str(path.resolve())
    if key not in _migrated:
        with _lock:
            if key not in _migrated:
                applied = _migrate_sqlite(conn)
                if applied:
                    print(f"[db] Đã áp dụng migration {applied} cho {path}")
                _migrated.add(key)
    return SqliteConnection(conn)


# ------------------------------------------------------------- PostgreSQL
class PgRow(dict):
    """Row đọc được như sqlite3.Row: row[0], row["col"], dict(row)."""

    def __init__(self, columns: list[str], values) -> None:
        super().__init__(zip(columns, values))
        self._values = tuple(values)

    def __getitem__(self, key):
        return self._values[key] if isinstance(key, int) else super().__getitem__(key)


def _row_factory(cursor):
    columns = [c.name for c in cursor.description] if cursor.description else []
    return lambda values: PgRow(columns, values)


class PgCursor:
    """Cursor psycopg + thuộc tính lastrowid như sqlite3."""

    def __init__(self, cursor, lastrowid: int | None) -> None:
        self._cursor = cursor
        self.lastrowid = lastrowid

    def __getattr__(self, name):
        return getattr(self._cursor, name)

    def __iter__(self):
        return iter(self._cursor)


class PgConnection:
    def __init__(self, pool: "ConnectionPool", conn) -> None:
        self._pool = pool
        self.raw = conn

    @staticmethod
    def _adapt(sql: str) -> str:
        return sql.replace("%", "%%").replace("?", "%s")

    def execute(self, sql: str, params=()) -> PgCursor:
        sql = self._adapt(sql)
        up = sql.upper()
        returning_id = (sql.lstrip().upper().startswith("INSERT") and "RETURNING" not in up
                        and "ON CONFLICT" not in up)
        if returning_id:
            sql += " RETURNING id"
        try:
            cur = self.raw.execute(sql, params)
        except psycopg.Error:
            self.raw.rollback()  # câu lệnh lỗi làm hỏng transaction → reset cho connection dùng lại
            raise
        return PgCursor(cur, cur.fetchone()[0] if returning_id else None)

    def executemany(self, sql: str, seq) -> None:
        try:
            with self.raw.cursor() as cur:
                cur.executemany(self._adapt(sql), list(seq))
        except psycopg.Error:
            self.raw.rollback()
            raise

    def commit(self) -> None:
        self.raw.commit()

    def close(self) -> None:
        try:
            self.raw.rollback()  # kết thúc transaction chỉ-đọc trước khi trả về pool
        except psycopg.Error:
            pass
        self._pool.putconn(self.raw)


def _migrate_postgres(conn) -> list[str]:
    """Áp migration trong một transaction, tuần tự hoá bằng advisory lock."""
    conn.execute("SELECT pg_advisory_xact_lock(7294002)")
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations "
                 "(version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    done = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    applied = []
    for path in sorted(PG_MIGRATIONS_DIR.glob("*.sql")):
        if path.stem in done:
            continue
        conn.execute(path.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_migrations (version, applied_at) VALUES (%s, %s)",
                     (path.stem, utc_now()))
        applied.append(path.stem)
    conn.commit()
    return applied


def _pool(url: str) -> "ConnectionPool":
    if psycopg is None:
        raise RuntimeError("Đặt DATABASE_URL nhưng chưa cài psycopg (pip install -r requirements.txt)")
    with _lock:
        if url not in _pools:
            _pools[url] = ConnectionPool(
                url, min_size=1, max_size=config.DB_POOL_SIZE,
                kwargs={"row_factory": _row_factory},
                check=ConnectionPool.check_connection,  # bỏ connection server đã đóng khi nhàn rỗi
                open=True)
        return _pools[url]


def _connect_postgres(url: str) -> PgConnection:
    pool = _pool(url)
    conn = PgConnection(pool, pool.getconn())
    if url not in _migrated:
        with _lock:
            if url not in _migrated:
                try:
                    applied = _migrate_postgres(conn.raw)
                except Exception:
                    conn.close()
                    raise
                if applied:
                    print(f"[db] Đã áp dụng migration {applied} cho {describe()}")
                _migrated.add(url)
    return conn


# ----------------------------------------------------------------- public
def connect():
    """Mở connection (PostgreSQL nếu có DATABASE_URL, ngược lại SQLite), tạo schema lần đầu."""
    url = config.database_url()
    return _connect_postgres(url) if url else _connect_sqlite()


def get_conn():
    """FastAPI dependency: một connection cho mỗi request."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def close_pools() -> None:
    for pool in _pools.values():
        pool.close()
    _pools.clear()
    _migrated.clear()


def date_bounds(date_from, date_to) -> tuple[str | None, str | None]:
    """Ngày theo múi giờ local → mốc UTC ISO [start, end) để so sánh với created_at."""
    from datetime import time

    def utc(d):
        return datetime.combine(d, time.min, local_tz()).astimezone(timezone.utc).strftime(UTC_FORMAT)

    return (utc(date_from) if date_from else None,
            utc(date_to + timedelta(days=1)) if date_to else None)
