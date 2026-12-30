"""登入把關:未登入拿不到任何資料;個資僅管理者;沒設密碼時不可登入。"""
from __future__ import annotations

import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from webapi import auth
from webapi.main import app

ADMIN, GA = "test-admin-password", "test-ga-password"


@pytest.fixture
def client(monkeypatch):
    app.dependency_overrides.clear()
    auth._fails.clear()
    monkeypatch.setenv("AUTH_ADMIN_PASSWORD", ADMIN)
    monkeypatch.setenv("AUTH_GA_PASSWORD", GA)
    return TestClient(app)      # 不進 lifespan:驗證發生在業務邏輯之前


def _login(client, user, password):
    return client.post("/api/login", json={"user": user, "password": password})


def _head(client, user, password):
    return {"Authorization": f"Bearer {_login(client, user, password).json()['token']}"}


def test_every_api_requires_login(client):
    """走訪 OpenAPI 全部端點:除白名單外,未登入一律 401 (含日後新增的)。"""
    n = 0
    for path, methods in app.openapi()["paths"].items():
        for m in methods:
            if (m.upper(), path) in auth.PUBLIC:
                continue
            r = client.request(m, re.sub(r"\{[^}]+\}", "north", path), json={})
            assert r.status_code == 401, (m, path, r.status_code)
            n += 1
    assert n > 30


def test_login_and_roles(client):
    assert client.get("/api/health").status_code == 200
    assert _login(client, "admin", "wrong").status_code == 401
    assert _login(client, "nobody", ADMIN).status_code == 401
    assert _login(client, "ga", ADMIN).status_code == 401
    ga, admin = _head(client, "ga", GA), _head(client, " Admin ", ADMIN)
    assert client.get("/api/networks", headers=ga).status_code == 200
    for path in ("/api/visit/recent", "/api/feedback"):
        assert client.get(path, headers=ga).status_code == 403, path
        assert client.get(path, headers=admin).status_code == 200, path


def test_forged_expired_and_rotated_tokens(client, monkeypatch):
    head = _head(client, "ga", GA)
    user, exp, sig = head["Authorization"].split(" ")[1].split(".")
    for bad in ("", "x", f"admin.{exp}.{sig}", f"ga.{int(exp) + 1}.{sig}", f"ga.{exp}.", f"nobody.{exp}.{sig}", "a.b.c"):
        assert client.get("/api/networks", headers={"Authorization": f"Bearer {bad}"}).status_code == 401, bad
    old = str(int(time.time()) - 1)
    assert auth.verify(f"ga.{old}.{auth._sign('ga', old, GA)}") is None
    monkeypatch.setenv("AUTH_GA_PASSWORD", "another-long-password")          # 改密碼 → 舊憑證失效
    assert client.get("/api/networks", headers=head).status_code == 401


def test_no_default_password(client, monkeypatch):
    monkeypatch.setenv("AUTH_GA_PASSWORD", "short")
    assert _login(client, "ga", "short").status_code == 401
    monkeypatch.delenv("AUTH_ADMIN_PASSWORD")
    assert _login(client, "admin", "").status_code == 503
    assert client.get("/api/networks").status_code == 401


def test_too_many_failures(client):
    for _ in range(auth.MAX_FAILS):
        assert _login(client, "admin", "wrong").status_code == 401
    assert _login(client, "admin", ADMIN).status_code == 429


def test_no_password_in_frontend():
    src = Path(__file__).resolve().parent.parent / "webui" / "src"
    for f in [*src.rglob("*.ts"), *src.rglob("*.tsx")]:
        assert not re.search(r"\bpass(word)?\s*:\s*[\"'][^\"']+[\"']", f.read_text(encoding="utf-8")), f
