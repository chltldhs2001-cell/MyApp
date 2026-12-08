"""사용 코드 테스트."""

import pytest
from fastapi.testclient import TestClient

from app import access, db
from app.main import MSG_ACCESS_REQUIRED, MSG_ACCESS_WRONG, app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    monkeypatch.delenv("ACCESS_CODE")  # 기본 코드 사용
    with TestClient(app) as test_client:
        yield test_client


def test_default_code_is_hashed():
    assert access.code_hash("daishin") == access.DEFAULT_CODE_HASH
    assert access.code_hash(" daishin ") == access.DEFAULT_CODE_HASH


def test_api_needs_code(client):
    response = client.get("/api/rules")
    assert response.status_code == 401
    assert response.json() == {"ok": False, "message": MSG_ACCESS_REQUIRED}
    assert client.get("/api/access").json() == {"ok": True, "data": {"granted": False}}


def test_static_page_is_open(client):
    assert client.get("/").status_code == 200


def test_wrong_code(client):
    response = client.post("/api/access", json={"code": "wrong"})
    assert response.status_code == 401
    assert response.json()["message"] == MSG_ACCESS_WRONG
    assert client.get("/api/rules").status_code == 401


def test_right_code_sets_cookie(client):
    response = client.post("/api/access", json={"code": "daishin"})
    assert response.json() == {"ok": True, "data": {"granted": True}}
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Max-Age=2592000" in cookie
    assert client.get("/api/access").json()["data"]["granted"] is True
    assert client.get("/api/rules").json()["ok"] is True


def test_changed_code_needs_new_entry(client, monkeypatch):
    client.post("/api/access", json={"code": "daishin"})
    monkeypatch.setenv("ACCESS_CODE", "새코드")
    assert client.get("/api/rules").status_code == 401
    assert client.post("/api/access", json={"code": "새코드"}).json()["ok"] is True
    assert client.get("/api/rules").status_code == 200


def test_empty_env_turns_code_off(client, monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "")
    assert client.get("/api/rules").status_code == 200
