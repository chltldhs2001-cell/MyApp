"""F5 초안 작성 테스트. 더미 자료와 가짜 AI 클라이언트만 쓴다."""

import io
import json
from types import SimpleNamespace

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app import ai, db, draft, extract
from app.main import app
from tests.dummy_files import NEW_DECK, build_docx, build_pdf, build_pptx, build_template_docx

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
RULE = {"id": 1, "name": "문장 길이", "kind": "auto", "description": "문장을 짧게 쓴다",
        "threshold": 180, "enabled": True}


def template():
    return draft.read_template(build_template_docx())


def slides():
    return extract.extract_slides("new.pptx", build_pptx(NEW_DECK))


# ---------- 양식 읽기 ----------

def test_template_sections_and_samples():
    t = template()
    assert [(s.heading, s.level) for s in t.sections] == [
        ("1. 사업 개요", 1), ("2. 자금 조달 구조", 1), ("3. 시장 현황", 1), ("3.1 임대 시장", 2),
        ("4. 주요 리스크", 1), ("5. 차주 및 보증인", 1), ("6. 심사 의견", 1),
    ]
    assert len(t.sections[0].samples) == 2
    assert t.sections[2].samples == []  # 바로 아래 소제목이 옴
    assert t.title_style is not None


def test_template_without_headings_is_error():
    with pytest.raises(draft.TemplateError) as error:
        draft.read_template(build_docx())
    assert error.value.message == draft.MSG_NO_HEADINGS


def test_count_todo():
    sections = [{"paragraphs": [{"text": "[확인 필요: 금리] 와 [확인 필요: 만기]"}, {"text": "내용"}]}]
    assert draft.count_todo(sections) == 2


# ---------- 초안 워드 ----------

DRAFT = {
    "title": "가상 물류센터 PF 심사보고서",
    "sections": [
        {"heading": "1. 사업 개요", "level": 1, "paragraphs": [{"text": "총 사업비는 1,350억원임."}]},
        {"heading": "3.1 임대 시장", "level": 2, "paragraphs": [{"text": "공실률 [확인 필요: 기준 시점]임."}]},
        {"heading": "9. 없는 수준", "level": 4, "paragraphs": [{"text": "가장 가까운 제목 스타일."}]},
    ],
}


def test_build_draft_docx_uses_template_styles():
    data = build_template_docx()
    doc = Document(io.BytesIO(draft.build_draft_docx(data, DRAFT)))
    rows = [(p.style.name, p.text) for p in doc.paragraphs]
    assert rows == [
        ("Title", "가상 물류센터 PF 심사보고서"),
        ("Heading 1", "1. 사업 개요"),
        ("Normal", "총 사업비는 1,350억원임."),
        ("Heading 2", "3.1 임대 시장"),
        ("Normal", "공실률 [확인 필요: 기준 시점]임."),
        ("Heading 2", "9. 없는 수준"),
        ("Normal", "가장 가까운 제목 스타일."),
    ]
    assert doc.tables == []  # 양식의 표와 예전 딜 내용은 넣지 않음
    highlighted = [r.text for r in doc.paragraphs[4].runs if r.font.highlight_color is not None]
    assert highlighted == ["[확인 필요: 기준 시점]"]


def test_template_is_not_changed():
    data = build_template_docx()
    before = bytes(data)
    draft.build_draft_docx(data, DRAFT)
    assert data == before


# ---------- AI 초안 ----------

class FakeStreamClient:
    """client.beta.messages.stream만 흉내 낸다."""

    def __init__(self, payload=None, error=None):
        self.calls, self.payload, self.error = [], payload, error
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self.stream))

    def stream(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        message = SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text=json.dumps(self.payload, ensure_ascii=False))],
        )
        return FakeStream(message)


class FakeStream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get_final_message(self):
        return self.message


def test_write_draft_maps_sections_in_template_order():
    payload = {"title": " 가상 물류센터 심사보고서 ", "sections": [
        {"section_id": 1, "paragraphs": [{"text": "선순위 950억원임.", "slides": [4, 99]}]},
        {"section_id": 0, "paragraphs": [{"text": "총 사업비 1,350억원임.", "slides": [2]}, {"text": " ", "slides": []}]},
    ]}
    client = FakeStreamClient(payload)
    result = ai.write_draft(slides(), template(), [RULE], client=client)
    assert result["title"] == "가상 물류센터 심사보고서"
    assert [s["heading"] for s in result["sections"]][:2] == ["1. 사업 개요", "2. 자금 조달 구조"]
    assert result["sections"][0]["paragraphs"] == [{"text": "총 사업비 1,350억원임.", "slides": [2]}]
    assert result["sections"][1]["paragraphs"][0]["slides"] == [4]  # 없는 슬라이드 99는 뺌
    assert result["sections"][2]["paragraphs"] == [{"text": ai.TODO_NO_CONTENT, "slides": []}]


def test_write_draft_request_shape():
    client = FakeStreamClient({"title": "t", "sections": []})
    ai.write_draft(slides(), template(), [RULE], client=client)
    call = client.calls[0]
    prompt = call["messages"][0]["content"]
    assert call["max_tokens"] == ai.DRAFT_MAX_TOKENS
    assert call["output_config"]["format"]["schema"] == ai.DRAFT_SCHEMA
    assert "<목차 section_id=0 수준=1>1. 사업 개요" in prompt
    assert "참고 문장: 본 건은 서울시 가상구" in prompt
    assert "- 문장 길이: 문장을 짧게 쓴다 (기준값: 공백 포함 180자 미만)" in prompt
    assert "<슬라이드 번호=2 제목=\"사업 개요\">" in prompt


def test_write_draft_skips_disabled_rules():
    client = FakeStreamClient({"title": "t", "sections": []})
    ai.write_draft(slides(), template(), [{**RULE, "enabled": False}], client=client)
    assert "[규칙]\n(없음)" in client.calls[0]["messages"][0]["content"]


def test_write_draft_error():
    with pytest.raises(ai.AiError):
        ai.write_draft(slides(), template(), [], client=FakeStreamClient(error=RuntimeError("x")))


def test_demo_draft(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    result = ai.write_draft(slides(), template(), [])
    by_heading = {s["heading"]: s["paragraphs"] for s in result["sections"]}
    assert by_heading["1. 사업 개요"][0]["slides"] == [2]
    assert "총 사업비 1,350억원" in by_heading["1. 사업 개요"][0]["text"]
    assert by_heading["5. 차주 및 보증인"] == [{"text": ai.TODO_NO_CONTENT, "slides": []}]


# ---------- API ----------

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    with TestClient(app) as test_client:
        yield test_client


def post_draft(client, ppt=("new.pptx", None, PPTX), template_file=None):
    name, data, media = ppt
    return client.post("/api/draft", files={
        "ppt_file": (name, data if data is not None else build_pptx(NEW_DECK), media),
        "template_file": template_file or ("template.docx", build_template_docx(), DOCX),
    })


def test_api_draft_demo(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    body = post_draft(client).json()
    assert body["ok"] is True
    data = body["data"]
    assert data["demo"] is True
    assert data["summary"]["sections"] == 7
    assert data["summary"]["todo"] == draft.count_todo(data["sections"])


def test_api_draft_ai_failure(client, monkeypatch):
    def broken(*args):
        raise ai.AiError("실패")
    monkeypatch.setattr(ai, "write_draft", broken)
    response = post_draft(client)
    assert response.status_code == 502
    assert response.json()["message"] == "초안을 만들지 못했습니다. 잠시 후 다시 시도해 주세요"


def test_api_draft_errors(client):
    assert post_draft(client, ppt=("a.docx", b"x", DOCX)).json()["message"] == extract.MSG_BAD_FORMAT
    wrong_template = ("t.pptx", b"x", PPTX)
    assert post_draft(client, template_file=wrong_template).json()["message"] == "워드(.docx) 파일만 올릴 수 있습니다"
    no_headings = ("t.docx", build_docx(), DOCX)
    assert post_draft(client, template_file=no_headings).json()["message"] == draft.MSG_NO_HEADINGS
    blank_pdf = ("scan.pdf", build_pdf([[]]), "application/pdf")
    assert post_draft(client, ppt=blank_pdf).json()["message"] == \
        "글자를 읽을 수 없는 PDF입니다(스캔/이미지). PPT 파일로 올려 주세요"


def test_api_draft_docx(client):
    response = client.post("/api/draft/docx", files={
        "template_file": ("template.docx", build_template_docx(), DOCX),
    }, data={"content": json.dumps(DRAFT, ensure_ascii=False), "ppt_name": "새 심의.pptx"})
    assert response.status_code == 200
    assert "filename*=UTF-8''%EC%83%88%20%EC%8B%AC%EC%9D%98_" in response.headers["content-disposition"]
    assert Document(io.BytesIO(response.content)).paragraphs[1].text == "1. 사업 개요"
