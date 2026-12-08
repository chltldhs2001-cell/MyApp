"""POST /api/compare 테스트 (더미 파일만 사용)."""

from fastapi.testclient import TestClient

from app import extract
from app.main import app
from tests.dummy_files import NEW_DECK, OLD_DECK, build_pdf, build_pptx

client = TestClient(app)
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def post(old: tuple, new: tuple):
    return client.post("/api/compare", files={"old_file": old, "new_file": new})


def test_compare_pptx_files():
    response = post(("old.pptx", build_pptx(OLD_DECK), PPTX), ("new.pptx", build_pptx(NEW_DECK), PPTX))
    body = response.json()
    assert body["ok"] is True
    assert body["data"]["has_pdf"] is False
    assert body["data"]["summary"]["total"] == 10


def test_compare_marks_pdf():
    pdf = build_pdf([["Overview", "Cost 1,200"]])
    pdf_new = build_pdf([["Overview", "Cost 1,350"]])
    body = post(("a.pdf", pdf, "application/pdf"), ("b.pdf", pdf_new, "application/pdf")).json()
    assert body["ok"] is True
    assert body["data"]["has_pdf"] is True
    assert body["data"]["summary"]["number"] == 1


def test_wrong_format_message():
    response = post(("a.xlsx", b"x", "application/octet-stream"), ("new.pptx", build_pptx(NEW_DECK), PPTX))
    assert response.status_code == 400
    assert response.json() == {"ok": False, "message": extract.MSG_BAD_FORMAT}


def test_scanned_pdf_message():
    body = post(("scan.pdf", build_pdf([[]]), "application/pdf"), ("new.pptx", build_pptx(NEW_DECK), PPTX)).json()
    assert body == {"ok": False, "message": extract.MSG_NO_TEXT_PDF}
