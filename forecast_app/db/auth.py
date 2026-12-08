"""Đăng ký / đăng nhập: mật khẩu băm bcrypt, token JWT (HS256)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator

import secrets

from .. import config
from ..hub_auth_client import HubAuthError, HubVerifier
from .core import IntegrityError, connect, get_conn, utc_now

router = APIRouter(prefix="/api/v1/auth", tags=["Tài khoản"])
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("ascii"))
    except ValueError:
        return False


def create_token(user_id: int, username: str) -> tuple[str, int]:
    lifetime = config.JWT_EXPIRE_MINUTES * 60
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "username": username, "iat": now,
               "exp": now + timedelta(seconds=lifetime)}
    return jwt.encode(payload, config.jwt_secret(), algorithm=config.JWT_ALGORITHM), lifetime


# --- Đăng nhập chung (Hub Auth): token RS256 do dịch vụ xác thực trung tâm ký, xác minh bằng JWKS ---
_hub = HubVerifier()


def _resolve_hub_user(claims: dict) -> int:
    """Tài khoản Hub -> tài khoản cục bộ `hub-<sub>` (tạo lần đầu, mật khẩu ngẫu nhiên không ai biết)."""
    name = f"hub-{claims['sub']}"
    conn = connect()
    try:
        row = conn.execute("SELECT id FROM users WHERE username = ?", (name,)).fetchone()
        if row is not None:
            return row["id"]
        try:
            return create_user(conn, name, secrets.token_urlsafe(32))
        except IntegrityError:
            return conn.execute("SELECT id FROM users WHERE username = ?", (name,)).fetchone()["id"]
    finally:
        conn.close()


def _decode_hub_token(token: str) -> dict:
    try:
        claims = _hub.verify(token)
    except HubAuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from None
    # Tên cục bộ luôn là hub-<id>, không dùng tên do người dùng chọn để không ai mạo danh "admin".
    return {"id": _resolve_hub_user(claims), "username": f"hub-{claims['sub']}"}


def decode_token(token: str) -> dict:
    try:
        if jwt.get_unverified_header(token).get("alg") == "RS256":
            return _decode_hub_token(token)
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token không hợp lệ")
    try:
        payload = jwt.decode(token, config.jwt_secret(), algorithms=[config.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Phiên đăng nhập đã hết hạn")
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token không hợp lệ")
    return {"id": int(payload["sub"]), "username": payload.get("username", "")}


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Cần đăng nhập",
                            headers={"WWW-Authenticate": "Bearer"})
    return decode_token(credentials.credentials)


def viewer_usernames() -> set[str]:
    """Tài khoản được dùng trang SQL; không đăng ký được từ web."""
    return set(config.SQL_VIEWER_USERS)


class Credentials(BaseModel):
    username: str = Field(..., min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(..., min_length=6, max_length=72)

    @field_validator("password")
    @classmethod
    def bcrypt_limit(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:  # bcrypt chỉ băm 72 byte đầu
            raise ValueError("Mật khẩu tối đa 72 byte")
        return value


def _token_response(user_id: int, username: str) -> dict:
    token, lifetime = create_token(user_id, username)
    return {"access_token": token, "token_type": "bearer", "expires_in": lifetime,
            "user": {"id": user_id, "username": username,
                     "is_admin": username.lower() in viewer_usernames()}}


def create_user(conn, username: str, password: str) -> int:
    cur = conn.execute("INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                       (username, hash_password(password), utc_now()))
    conn.commit()
    return cur.lastrowid


def ensure_admins(conn, log=print) -> None:
    """Tạo (hoặc đặt lại mật khẩu) các tài khoản SQL_VIEWER_USERS theo ADMIN_PASSWORD.
    Không có ADMIN_PASSWORD thì không có tài khoản admin và trang SQL đóng."""
    import os

    password = os.getenv("ADMIN_PASSWORD")
    if not password:
        return
    for name in sorted(viewer_usernames()):
        row = conn.execute("SELECT id, password_hash FROM users WHERE lower(username) = lower(?)",
                           (name,)).fetchone()
        if row is None:
            try:
                create_user(conn, name, password)
                log(f"[seed] Đã tạo tài khoản quản trị: {name} (mật khẩu = ADMIN_PASSWORD)")
            except IntegrityError:  # worker khác vừa tạo
                pass
        elif not verify_password(password, row["password_hash"]):
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                         (hash_password(password), row["id"]))
            conn.commit()
            log(f"[seed] Đã cập nhật mật khẩu quản trị {name} theo ADMIN_PASSWORD")


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: Credentials, conn=Depends(get_conn)):
    if body.username.lower().startswith("hub-"):
        raise HTTPException(409, "Tiền tố hub- dành cho tài khoản đăng nhập chung")
    if body.username.lower() in viewer_usernames():
        raise HTTPException(409, "Tên đăng nhập này được dành riêng")
    try:
        user_id = create_user(conn, body.username, body.password)
    except IntegrityError:
        raise HTTPException(409, "Tên đăng nhập đã tồn tại")
    return _token_response(user_id, body.username)


@router.post("/login")
def login(body: Credentials, conn=Depends(get_conn)):
    user = conn.execute("SELECT * FROM users WHERE lower(username) = lower(?)",
                        (body.username,)).fetchone()
    if user is None or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    return _token_response(user["id"], user["username"])


@router.get("/me")
def me(user: dict = Depends(current_user), conn=Depends(get_conn)):
    row = conn.execute("SELECT id, username, created_at FROM users WHERE id = ?",
                       (user["id"],)).fetchone()
    if row is None:
        raise HTTPException(401, "Tài khoản không còn tồn tại")
    return {**dict(row), "is_admin": row["username"].lower() in viewer_usernames()}
