"""POST /api/check, /api/docx/tracked 테스트. AI는 가짜로 바꾼다. 임시 DB만 쓴다."""

import io
import json

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app import ai, db
from app.main import MSG_WORD_FORMAT, app
from tests.dummy_files import build_docx

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(ai, "check_style_ai", lambda paragraphs, rules: [])
    with TestClient(app) as test_client:
        yield test_client


def test_check_docx_auto_rules(client):
    body = client.post("/api/check", files={"file": ("report.docx", build_docx(), DOCX)}).json()
    assert body["ok"] is True
    data = body["data"]
    assert data["source"] == "docx"
    assert data["ai_ok"] is True
    assert data["summary"] == {"total": 3, "auto": 3, "ai": 0}
    assert [i["id"] for i in data["issues"]] == [0, 1, 2]


def test_check_pasted_text(client):
    body = client.post("/api/check", data={"text": "사업으로 진행함.\n문제 없음."}).json()
    assert body["data"]["source"] == "text"
    assert body["data"]["summary"]["total"] == 1


def test_check_wrong_format(client):
    body = client.post("/api/check", files={"file": ("report.pdf", b"x", "application/pdf")}).json()
    assert body == {"ok": False, "message": MSG_WORD_FORMAT}


def test_ai_failure_keeps_auto_results(client, monkeypatch):
    def broken(paragraphs, rules):
        raise ai.AiError("실패")
    monkeypatch.setattr(ai, "check_style_ai", broken)
    data = client.post("/api/check", data={"text": "사업으로 진행함."}).json()["data"]
    assert data["ai_ok"] is False
    assert data["summary"]["auto"] == 1


def test_disabled_rules_are_not_applied(client):
    for rule in client.get("/api/rules").json()["data"]:
        client.patch(f"/api/rules/{rule['id']}/enabled", json={"enabled": False})
    data = client.post("/api/check", data={"text": "사업으로 진행함."}).json()["data"]
    assert data["summary"]["total"] == 0


def test_tracked_docx_download(client):
    old = "임차인 확보 지연 가능성이 있음."
    edits = [{"paragraph": 4, "start": 0, "end": len(old), "old": old, "new": "임차인 확보가 늦어질 수 있음."}]
    response = client.post(
        "/api/docx/tracked",
        files={"file": ("심사보고서.docx", build_docx(), DOCX)},
        data={"edits": json.dumps(edits, ensure_ascii=False)},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == DOCX
    assert "%EC%88%98%EC%A0%95%EB%B3%B8" in response.headers["content-disposition"]  # '수정본'
    doc = Document(io.BytesIO(response.content))
    assert doc.paragraphs[4]._p.xpath(".//w:ins")
