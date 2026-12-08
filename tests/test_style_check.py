"""F3 문장 나누기와 자동 규칙 테스트 (더미 자료만 사용)."""

from app import style_check
from tests.dummy_files import build_docx

RULES = [
    {"id": 1, "rule_key": "sentence_length", "name": "문장 길이", "kind": "auto",
     "description": "", "threshold": 180, "enabled": True},
    {"id": 2, "rule_key": "euro", "name": "\"으로\" 표현", "kind": "auto",
     "description": "", "threshold": None, "enabled": True},
    {"id": 3, "rule_key": None, "name": "주어·서술어 호응", "kind": "ai",
     "description": "", "threshold": None, "enabled": True},
]


def test_split_sentences_keeps_decimals():
    sentences = style_check.split_sentences(0, "  금리는 연 5.5%임. 만기는 3년임.  ")
    assert [s.text for s in sentences] == ["금리는 연 5.5%임.", "만기는 3년임."]
    assert [s.id for s in sentences] == ["p0s0", "p0s1"]
    text = "  금리는 연 5.5%임. 만기는 3년임.  "
    assert all(text[s.start:s.end] == s.text for s in sentences)


def test_docx_reads_body_paragraphs_only():
    paragraphs = style_check.paragraphs_from_docx(build_docx())
    texts = [p.text for p in paragraphs]
    assert texts[0] == "가상 물류센터 PF 심사보고서"
    assert all("800억원으로 구성" not in t for t in texts)  # 표 안 내용은 제외
    assert paragraphs[1].index == 2  # 빈 문단은 빼되 원래 번호는 유지
    assert paragraphs[2].text == "대주단은 선순위 800억원을 대출함. 금리는 연 5.5%임."  # run 여러 개


def test_auto_rules():
    paragraphs = style_check.paragraphs_from_docx(build_docx())
    issues = style_check.auto_issues(paragraphs, RULES)
    by_rule = {}
    for issue in issues:
        by_rule.setdefault(issue["rule_name"], []).append(issue["original"])
    assert by_rule["\"으로\" 표현"] == [
        "본 건은 경기도 가상시에 물류센터를 개발하는 사업으로 총 사업비는 1,200억원임.",
        paragraphs[-1].text,
    ]
    assert by_rule["문장 길이"] == [paragraphs[-1].text]
    assert all(issue["suggestion"] is None for issue in issues)  # 자동 규칙은 직접 수정


def test_disabled_rule_is_skipped():
    rules = [dict(RULES[1], enabled=False)]
    paragraphs = style_check.paragraphs_from_text("사업으로 진행함.")
    assert style_check.auto_issues(paragraphs, rules) == []


def test_length_threshold_counts_spaces():
    rule = dict(RULES[0], threshold=10)
    assert style_check.too_long("가 나 다 라 마", rule) is False   # 9자
    assert style_check.too_long("가 나 다 라 마 ", rule) is True   # 10자


def test_pasted_text_lines_are_paragraphs():
    paragraphs = style_check.paragraphs_from_text("첫 문단임.\n\n둘째 문단임. 끝.")
    assert [p.index for p in paragraphs] == [0, 1]
    assert [s.text for s in paragraphs[1].sentences] == ["둘째 문단임.", "끝."]
