"""예시 모드(API 키 없음) 테스트. AI를 부르지 않는다."""

import pytest

from app import ai, extract, style_check
from tests.dummy_files import build_docx

AI_RULE = {"id": 3, "rule_key": None, "name": "주어·서술어 호응", "kind": "ai",
           "description": "", "threshold": None, "enabled": True}


@pytest.fixture
def no_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def test_demo_mode_follows_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert ai.demo_mode() is True
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    assert ai.demo_mode() is False


def test_demo_style_splits_long_sentence(no_key):
    paragraphs = style_check.paragraphs_from_docx(build_docx())
    issues = ai.check_style_ai(paragraphs, [AI_RULE])
    assert len(issues) == 1
    assert issues[0]["kind"] == "ai"
    assert "예상됨. 준공 후" in issues[0]["suggestion"]


def test_demo_reflect_finds_numbers(no_key):
    report = extract.read_report(build_docx())
    changes = [
        {"id": 0, "slide": "슬라이드 3", "title": "자금", "old": "800", "new": "950"},
        {"id": 1, "slide": "슬라이드 2", "title": "개요", "old": "총 사업비 1,200억원", "new": "총 사업비 1,350억원"},
        {"id": 2, "slide": "슬라이드 3", "title": "자금", "old": "66.7%", "new": "70.4%"},
        {"id": 3, "slide": "슬라이드 4", "title": "시장", "old": "", "new": "추가된 줄"},
    ]
    results = ai.find_reflect_locations(report, changes)
    assert [r["location"] for r in results] == ["body", "body", "none", "none"]
    assert results[0]["suggestion"] == "대주단은 선순위 950억원을 대출함. 금리는 연 5.5%임."
    assert "총 사업비는 1,350억원임" in results[1]["suggestion"]


def test_demo_number_needs_whole_match(no_key):
    report = extract.read_report(build_docx(["금액은 1,800억원임."], None))
    changes = [{"id": 0, "slide": "s", "title": "t", "old": "800", "new": "950"}]
    assert ai.find_reflect_locations(report, changes)[0]["location"] == "none"
