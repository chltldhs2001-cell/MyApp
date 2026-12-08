"""예상하지 못한 서버 오류도 JSON 형식으로 돌려주는지 확인한다."""

from fastapi.testclient import TestClient

from app import db
from app.main import MSG_SERVER_ERROR, app


def test_unexpected_error_is_json(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")

    def broken():
        raise RuntimeError("DB 고장")

    with TestClient(app, raise_server_exceptions=False) as client:
        monkeypatch.setattr(db, "list_rules", broken)
        response = client.get("/api/rules")
    assert response.status_code == 500
    assert response.json() == {"ok": False, "message": MSG_SERVER_ERROR}
