import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.init_db import init_db
from app.main import app


@pytest.fixture(scope="module")
def client():
    db = SessionLocal()
    try:
        init_db(db)
    finally:
        db.close()
    with TestClient(app) as c:
        yield c


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_login_and_me(client):
    # Invalid login
    bad = client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "wrongpassword"},
    )
    assert bad.status_code == 401

    # Valid login
    res = client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "admin"},
    )
    assert res.status_code == 200
    assert "access_token" not in res.json()

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "admin"
    assert me.json()["role"] == "administrator"


def test_login_uses_http_only_cookie_and_rejects_cross_origin_mutations(client):
    login_res = client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "admin", "remember_me": "false"},
    )
    assert login_res.status_code == 200
    cookie = login_res.headers.get("set-cookie", "").lower()
    assert "nexusops_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "max-age=" not in cookie

    # Same-origin cookie auth works without JavaScript handling a bearer token.
    assert client.get("/api/auth/me").status_code == 200
    blocked = client.post("/api/auth/logout")
    assert blocked.status_code == 403
    allowed = client.post("/api/auth/logout", headers={"Origin": "http://localhost:5173"})
    assert allowed.status_code == 200


def test_rbac_and_dashboard(client):
    res = client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "admin"},
    )
    token = res.cookies.get("nexusops_session")
    headers = {"Authorization": f"Bearer {token}"}

    # Unauthenticated dashboard fails
    client.cookies.clear()
    assert client.get("/api/dashboard/stats").status_code == 401

    # Authenticated dashboard succeeds
    dash = client.get("/api/dashboard/stats", headers=headers)
    assert dash.status_code == 200
    data = dash.json()
    assert "total_hosts" in data
    assert "recent_jobs" in data
