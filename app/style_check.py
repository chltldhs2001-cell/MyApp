"""F3 상사 스타일 점검: 문장 나누기와 자동 규칙 (AI 없이).

AI 규칙은 ai.py에서 처리한다.
"""

import io
import re
from dataclasses import dataclass, field

from docx import Document

# 문장 끝: 마침표·물음표·느낌표 뒤에 공백이 오는 곳 (3.5 같은 소수점은 나누지 않음)
SENTENCE_END_RE = re.compile(r"(?<=[.?!。])\s+")

RULE_LENGTH = "sentence_length"
RULE_EURO = "euro"
EURO_WORD = "으로"


@dataclass
class Sentence:
    id: str
    start: int  # 문단 안 시작 위치
    end: int
    text: str


@dataclass
class Paragraph:
    index: int  # 워드 본문 문단 번호 (빈 문단 포함한 순서)
    text: str
    sentences: list[Sentence] = field(default_factory=list)


# ---------- 입력 읽기 ----------

def paragraphs_from_docx(data: bytes) -> list[Paragraph]:
    """워드 본문 문단만 읽는다 (표·머리글·바닥글 제외). 빈 문단은 뺀다."""
    doc = Document(io.BytesIO(data))
    return [make_paragraph(i, p.text) for i, p in enumerate(doc.paragraphs) if p.text.strip()]


def paragraphs_from_text(text: str) -> list[Paragraph]:
    """붙여넣은 글: 줄 하나를 문단 하나로 본다."""
    lines = [line for line in text.splitlines() if line.strip()]
    return [make_paragraph(i, line) for i, line in enumerate(lines)]


def make_paragraph(index: int, text: str) -> Paragraph:
    return Paragraph(index, text, split_sentences(index, text))


def split_sentences(index: int, text: str) -> list[Sentence]:
    """문단을 문장으로 나누고 문단 안 위치를 기록한다. 앞뒤 공백은 뺀다."""
    sentences = []
    pos = 0
    for part in SENTENCE_END_RE.split(text):
        start = text.index(part, pos)
        pos = start + len(part)
        stripped = part.strip()
        if not stripped:
            continue
        start += len(part) - len(part.lstrip())
        sentences.append(Sentence(f"p{index}s{len(sentences)}", start, start + len(stripped), stripped))
    return sentences


# ---------- 자동 규칙 ----------

def auto_issues(paragraphs: list[Paragraph], rules: list[dict]) -> list[dict]:
    """켜진 자동 규칙(문장 길이, "으로" 표현)으로 지적 목록을 만든다."""
    issues = []
    for rule in rules:
        check = AUTO_CHECKS.get(rule.get("rule_key"))
        if rule["kind"] != "auto" or not rule["enabled"] or check is None:
            continue
        for paragraph in paragraphs:
            for sentence in paragraph.sentences:
                if check(sentence.text, rule):
                    issues.append(make_issue(rule, paragraph, sentence, None))
    return issues


def too_long(text: str, rule: dict) -> bool:
    """공백 포함 글자 수가 기준값 이상이면 지적."""
    return rule["threshold"] is not None and len(text) >= rule["threshold"]


def has_euro(text: str, rule: dict) -> bool:
    return EURO_WORD in text


AUTO_CHECKS = {RULE_LENGTH: too_long, RULE_EURO: has_euro}


def make_issue(rule: dict, paragraph: Paragraph, sentence: Sentence, suggestion: str | None) -> dict:
    """지적 한 건. suggestion이 None이면 화면에 '직접 수정'으로 표시한다."""
    return {
        "rule_id": rule["id"],
        "rule_name": rule["name"],
        "kind": rule["kind"],
        "sentence_id": sentence.id,
        "paragraph": paragraph.index,
        "start": sentence.start,
        "end": sentence.end,
        "original": sentence.text,
        "suggestion": suggestion,
    }


def sentence_index(paragraphs: list[Paragraph]) -> dict:
    """문장 id → (문단, 문장)."""
    return {s.id: (p, s) for p in paragraphs for s in p.sentences}


def summarize(issues: list[dict]) -> dict:
    auto = sum(1 for i in issues if i["kind"] == "auto")
    return {"total": len(issues), "auto": auto, "ai": len(issues) - auto}


def paragraphs_to_json(paragraphs: list[Paragraph]) -> list[dict]:
    return [
        {
            "index": p.index,
            "text": p.text,
            "sentences": [{"id": s.id, "start": s.start, "end": s.end} for s in p.sentences],
        }
        for p in paragraphs
    ]
