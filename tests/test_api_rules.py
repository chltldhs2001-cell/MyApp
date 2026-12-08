"""F4 스타일 규칙 API 테스트. 임시 DB 파일만 쓴다."""

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import MSG_SAVE_FAILED, app

FAILED = {"ok": False, "message": MSG_SAVE_FAILED}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    with TestClient(app) as test_client:  # 시작 시 init_db 실행
        yield test_client


def rules(client):
    return client.get("/api/rules").json()["data"]


def test_add_rule_is_ai_and_enabled(client):
    body = client.post("/api/rules", json={"name": " 결론 먼저 ", "description": "결론을 첫 문장에 쓴다"}).json()
    assert body["ok"] is True
    rule = body["data"]
    assert (rule["name"], rule["kind"], rule["enabled"], rule["threshold"]) == ("결론 먼저", "ai", True, None)
    assert len(rules(client)) == 5


def test_add_rule_with_empty_name_fails(client):
    response = client.post("/api/rules", json={"name": "  ", "description": "설명"})
    assert response.json() == FAILED
    assert len(rules(client)) == 4


def put(client, rule_id, body, password="0131"):
    return client.put(f"/api/rules/{rule_id}", json={**body, "password": password})


def test_update_threshold_of_length_rule(client):
    length = rules(client)[0]
    body = put(client, length["id"], {
        "name": "문장 길이", "description": "너무 긴 문장", "threshold": 150,
    }).json()
    assert body["data"]["threshold"] == 150
    assert body["data"]["description"] == "너무 긴 문장"


def test_length_rule_needs_valid_threshold(client):
    length = rules(client)[0]
    assert put(client, length["id"], {"name": "문장 길이", "description": "설명", "threshold": 0}).json() == FAILED
    assert put(client, length["id"], {"name": "문장 길이", "description": "설명"}).json() == FAILED
    assert put(client, length["id"], {"name": "문장 길이", "description": "설명", "threshold": "abc"}).json() == FAILED
    assert rules(client)[0]["threshold"] == 180


def test_ai_rule_ignores_threshold(client):
    ai_rule = rules(client)[2]
    body = put(client, ai_rule["id"], {
        "name": "호응", "description": "주어와 서술어", "threshold": 99,
    }).json()
    assert body["data"]["threshold"] is None


def test_update_needs_password(client):
    rule = rules(client)[2]
    body = {"name": "바뀐 이름", "description": "설명"}
    response = put(client, rule["id"], body, password="1234")
    assert response.status_code == 403
    assert response.json() == {"ok": False, "message": "비밀번호가 맞지 않습니다"}
    assert client.put(f"/api/rules/{rule['id']}", json=body).status_code == 403  # 비밀번호 없음
    assert rules(client)[2]["name"] == rule["name"]


def test_toggle_enabled(client):
    rule_id = rules(client)[1]["id"]
    body = client.patch(f"/api/rules/{rule_id}/enabled", json={"enabled": False}).json()
    assert body["data"]["enabled"] is False
    assert rules(client)[1]["enabled"] is False


def delete(client, rule_id, password="0131"):
    return client.request("DELETE", f"/api/rules/{rule_id}", json={"password": password})


def test_delete_rule(client):
    rule_id = rules(client)[3]["id"]
    assert delete(client, rule_id).json() == {"ok": True, "data": None}
    assert len(rules(client)) == 3
    assert delete(client, rule_id).json() == FAILED


def test_delete_needs_password(client):
    rule_id = rules(client)[3]["id"]
    response = delete(client, rule_id, password="1234")
    assert response.status_code == 403
    assert response.json() == {"ok": False, "message": "비밀번호가 맞지 않습니다"}
    assert client.delete(f"/api/rules/{rule_id}").json() == FAILED  # 비밀번호 없음
    assert len(rules(client)) == 4


def test_delete_password_from_env(client, monkeypatch):
    monkeypatch.setenv("DELETE_PASSWORD", "9999")
    rule_id = rules(client)[3]["id"]
    assert delete(client, rule_id).status_code == 403
    assert delete(client, rule_id, password="9999").json()["ok"] is True


def test_auto_rules_cannot_be_deleted(client):
    for rule in rules(client)[:2]:  # 문장 길이, "으로" 표현
        assert delete(client, rule["id"]).json() == FAILED
    assert len(rules(client)) == 4


def test_missing_rule_fails(client):
    assert put(client, 999, {"name": "a", "description": "b"}).json() == FAILED
    assert client.patch("/api/rules/999/enabled", json={"enabled": True}).json() == FAILED
