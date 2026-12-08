"""Xac minh token cua dich vu Hub Auth trong mot du an bat ky (chi can PyJWT[crypto]).

Du an KHONG giu bi mat dung chung: chi tai JWKS (khoa cong khai) va kiem tra chu ky RS256,
han dung va issuer. Khoa duoc cache; khi gap kid la (xoay khoa) se tai lai JWKS toi da 1 lan/30 giay.

Dung (FastAPI):
    from hub_auth_client import HubVerifier
    verifier = HubVerifier()                       # doc HUB_JWKS_URL, HUB_ISSUER tu moi truong
    claims = verifier.verify(token)                # -> {"sub": "12", "username": "...", ...}
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request

import jwt


# Gia tri cong khai (khong bi mat) cua Hub Auth dang chay; co the ghi de bang bien moi truong.
DEFAULT_JWKS_URL = "https://psix-hub-auth.onrender.com/.well-known/jwks.json"
DEFAULT_ISSUER = "https://psix-hub-auth.onrender.com"


class HubAuthError(Exception):
    pass


class HubVerifier:
    def __init__(self, jwks_url: str | None = None, issuer: str | None = None, ttl: int = 600):
        self.jwks_url = jwks_url or os.getenv("HUB_JWKS_URL") or DEFAULT_JWKS_URL
        self.issuer = issuer or os.getenv("HUB_ISSUER") or DEFAULT_ISSUER
        self.ttl = ttl
        self._keys: dict[str, object] = {}
        self._fetched = 0.0
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return bool(self.jwks_url and self.issuer)

    def _refresh(self) -> None:
        with urllib.request.urlopen(self.jwks_url, timeout=6) as r:  # noqa: S310
            data = json.load(r)
        self._keys = {k["kid"]: jwt.algorithms.RSAAlgorithm.from_jwk(k) for k in data.get("keys", [])}
        self._fetched = time.time()

    def _key_for(self, kid: str):
        now = time.time()
        with self._lock:
            if kid in self._keys and now - self._fetched < self.ttl:
                return self._keys[kid]
            if now - self._fetched > 30 or not self._keys:
                try:
                    self._refresh()
                except Exception as exc:  # noqa: BLE001
                    if kid in self._keys:  # auth tam thoi khong truy cap duoc: dung khoa da cache
                        return self._keys[kid]
                    raise HubAuthError("Khong tai duoc JWKS cua dich vu xac thuc") from exc
            if kid not in self._keys:
                raise HubAuthError("Khoa ky khong ton tai")
            return self._keys[kid]

    def verify(self, token: str) -> dict:
        if not self.enabled:
            raise HubAuthError("Chua cau hinh HUB_JWKS_URL / HUB_ISSUER")
        try:
            kid = jwt.get_unverified_header(token).get("kid", "")
            return jwt.decode(token, self._key_for(kid), algorithms=["RS256"], issuer=self.issuer,
                              options={"require": ["exp", "sub", "iss"]})
        except jwt.ExpiredSignatureError as exc:
            raise HubAuthError("Phien dang nhap het han") from exc
        except jwt.InvalidTokenError as exc:
            raise HubAuthError("Token khong hop le") from exc
