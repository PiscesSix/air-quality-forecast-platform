"""Đăng nhập chung: token RS256 của Hub Auth được chấp nhận, tạo tài khoản hub-<id>, không thể mạo danh admin."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from forecast_app.db import auth
from forecast_app.hub_auth_client import HubVerifier
from fastapi.testclient import TestClient

from forecast_app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def hub_token(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    v = HubVerifier("http://hub/jwks", "http://hub")
    v._keys = {"k1": key.public_key()}
    v._fetched = time.time()
    monkeypatch.setattr(auth, "_hub", v)

    def make(sub="77", username="admin", iss="http://hub", exp=3600):
        now = int(time.time())
        return jwt.encode({"iss": iss, "sub": sub, "username": username, "iat": now, "exp": now + exp}, key,
                          algorithm="RS256", headers={"kid": "k1"})
    return make


def test_hub_token_maps_to_local_account(client, hub_token):
    h = {"Authorization": f"Bearer {hub_token()}"}
    a = client.get("/api/v1/auth/me", headers=h)
    assert a.status_code == 200 and a.json()["username"] == "hub-77"
    assert client.get("/api/v1/auth/me", headers=h).json()["id"] == a.json()["id"]


def test_hub_user_named_admin_is_not_admin(client, hub_token):
    h = {"Authorization": f"Bearer {hub_token(sub='5', username='admin')}"}
    assert client.get("/api/v1/auth/me", headers=h).json()["username"] == "hub-5"
    assert client.get("/api/v1/sql/tables", headers=h).status_code in (403, 404)


def test_bad_hub_tokens_and_reserved_prefix(client, hub_token):
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {hub_token(iss='http://evil')}"}).status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {hub_token(exp=-5)}"}).status_code == 401
    assert client.post("/api/v1/auth/register", json={"username": "hub-1", "password": "secret123"}).status_code == 409
