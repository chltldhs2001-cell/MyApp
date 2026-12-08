"""F2 반영 위치 안내 테스트. AI는 가짜 클라이언트, 자료는 더미만 사용."""

import io
import json

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app import ai, db, extract
from app.docx_tracked import Edit, build_tracked_docx, merge_texts
from app.main import MSG_REFLECT_FAILED, app
from tests.dummy_files import build_docx
from tests.test_ai import FakeClient
from tests.test_docx_tracked import paragraph_views

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CHANGES = [
    {"id": 0, "slide": "슬라이드 3", "title": "자금 조달 구조", "old": "800", "new": "950"},
    {"id": 1, "slide": "슬라이드 2", "title": "사업 개요", "old": "총 사업비 1,200억원", "new": "총 사업비 1,350억원"},
    {"id": 2, "slide": "슬라이드 3", "title": "시장 현황", "old": "", "new": "공실률 8.2%"},
]


def test_read_report_body_and_table_in_order():
    blocks = extract.read_report(build_docx())
    assert blocks[0].id == "P0" and blocks[0].kind == "body"
    assert blocks[1].id == "P2"  # 빈 문단(P1)은 빼되 번호는 유지
    table = [b for b in blocks if b.kind == "table"]
    assert [(b.id, b.text) for b in table][-1] == ("T1-1-1", "800억원으로 구성")
    assert blocks[-1].kind == "table"  # 표는 본문 뒤에 있음


def test_read_report_reads_every_table_cell():
    table = [["구분", "금액", "비율"]] + [[f"항목{i}", f"{i * 10}억원", "10%"] for i in range(30)]
    blocks = extract.read_report(build_docx(["본문"], table))
    cells = [b for b in blocks if b.kind == "table"]
    assert len(cells) == 93
    assert cells[-1].id == "T1-30-2"


def test_read_report_merged_cell_once():
    doc = Document(io.BytesIO(build_docx(["본문"], [["가", "나"], ["다", "라"]])))
    table = doc.tables[0]
    table.cell(0, 0).merge(table.cell(0, 1))
    buffer = io.BytesIO()
    doc.save(buffer)
    cells = [b for b in extract.read_report(buffer.getvalue()) if b.kind == "table"]
    assert [b.id for b in cells] == ["T1-0-0", "T1-1-0", "T1-1-1"]


def test_reflect_results_mapping():
    report = extract.read_report(build_docx())
    client = FakeClient({"results": [
        {"change_id": 0, "location": "body", "location_id": "P3",
         "suggestion": "대주단은 선순위 950억원을 대출함. 금리는 연 5.5%임."},
        {"change_id": 1, "location": "table", "location_id": "T1-1-1", "suggestion": "950억원으로 구성"},
        {"change_id": 2, "location": "body", "location_id": "P99", "suggestion": "없는 문단"},
    ]})
    results = ai.find_reflect_locations(report, CHANGES, client=client)
    assert [r["location"] for r in results] == ["body", "table", "none"]
    assert results[0]["paragraph"] == 3
    assert results[0]["original"] == "대주단은 선순위 800억원을 대출함. 금리는 연 5.5%임."
    assert results[1]["paragraph"] is None
    prompt = client.calls[0]["messages"][0]["content"]
    assert "<표 1>" in prompt and "(T1-1-1) 800억원으로 구성" in prompt
    assert "이전: (없음)" in prompt  # 추가된 내용


def test_missing_change_is_none():
    report = extract.read_report(build_docx())
    results = ai.find_reflect_locations(report, CHANGES[:1], client=FakeClient({"results": []}))
    assert results == [{"change_id": 0, "location": "none", "location_id": "", "paragraph": None,
                        "original": "", "suggestion": ""}]


def test_merge_two_suggestions_for_same_paragraph():
    old = "총 사업비는 1,200억원이며 준공은 2027년임."
    merged = merge_texts(old, ["총 사업비는 1,350억원이며 준공은 2027년임.", "총 사업비는 1,200억원이며 준공은 2028년임."])
    assert merged == "총 사업비는 1,350억원이며 준공은 2028년임."


def test_tracked_docx_merges_same_paragraph():
    old = "대주단은 선순위 800억원을 대출함. 금리는 연 5.5%임."
    edits = [
        Edit(3, 0, len(old), old, "대주단은 선순위 950억원을 대출함. 금리는 연 5.5%임."),
        Edit(3, 0, len(old), old, "대주단은 선순위 800억원을 대출함. 금리는 연 6.0%임."),
    ]
    result, applied = build_tracked_docx(build_docx(), edits)
    assert applied == 1
    p = Document(io.BytesIO(result)).paragraphs[3]._p
    assert paragraph_views(p) == ("대주단은 선순위 950억원을 대출함. 금리는 연 6.0%임.", old)


# ---------- API ----------

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    with TestClient(app) as test_client:
        yield test_client


def post_reflect(client, changes=CHANGES):
    return client.post(
        "/api/reflect",
        files={"file": ("report.docx", build_docx(), DOCX)},
        data={"changes": json.dumps(changes, ensure_ascii=False)},
    )


def test_api_reflect(client, monkeypatch):
    monkeypatch.setattr(ai, "find_reflect_locations", lambda report, changes: [{"change_id": 0}])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    body = post_reflect(client).json()
    assert body == {"ok": True, "data": {"results": [{"change_id": 0}], "demo": False}}


def test_api_reflect_ai_failure(client, monkeypatch):
    def broken(report, changes):
        raise ai.AiError("실패")
    monkeypatch.setattr(ai, "find_reflect_locations", broken)
    response = post_reflect(client)
    assert response.status_code == 502
    assert response.json() == {"ok": False, "message": MSG_REFLECT_FAILED}


def test_api_reflect_wrong_format(client):
    response = client.post("/api/reflect", files={"file": ("a.pptx", b"x", DOCX)}, data={"changes": "[]"})
    assert response.json()["message"] == "워드(.docx) 파일만 올릴 수 있습니다"
