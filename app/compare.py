"""F1 PPT 변경점 비교 (AI 없이 difflib만 사용)."""

import re
from difflib import SequenceMatcher

from app.extract import Slide

# 숫자: 1,200 / 3.5 / 12% 같은 덩어리를 하나로 본다
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*%?")
# 글자 비교 단위: 숫자는 통째로, 나머지는 한 글자씩
TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)*%?|.", re.DOTALL)
# 숫자 뼈대가 '#'과 기호·공백뿐이면 숫자만 있는 줄
NUMBER_ONLY_RE = re.compile(r"[#\s\-+~()]*#[#\s\-+~()]*")

SLIDE_MATCH_MIN = 0.5  # 슬라이드 짝짓기 최소 유사도
LINE_MATCH_MIN = 0.4   # 줄 짝짓기 최소 유사도
SLIDE_TEXT_LIMIT = 500  # 제목 없는 슬라이드 유사도 계산에 쓸 최대 글자 수


# ---------- 전체 흐름 ----------

def compare_slides(old: list[Slide], new: list[Slide]) -> dict:
    """두 슬라이드 목록을 비교해 화면에 보여 줄 결과를 만든다."""
    slides = [slide_result(old_s, new_s) for old_s, new_s in pair_slides(old, new)]
    slides = [s for s in slides if s["status"] != "changed" or s["changes"]]
    return {"summary": summarize(slides), "slides": slides}


def summarize(slides: list[dict]) -> dict:
    changes = [c for s in slides for c in s["changes"]]
    number = sum(1 for c in changes if c["type"] == "number")
    return {
        "total": len(changes),
        "number": number,
        "sentence": len(changes) - number,
        "added_slides": sum(1 for s in slides if s["status"] == "added"),
        "deleted_slides": sum(1 for s in slides if s["status"] == "deleted"),
    }


def slide_result(old_s: Slide | None, new_s: Slide | None) -> dict:
    """슬라이드 한 쌍의 결과. 한쪽이 없으면 추가/삭제 슬라이드."""
    base = {
        "old_no": old_s.number if old_s else None,
        "new_no": new_s.number if new_s else None,
        "title": (new_s or old_s).title,
        "changes": [],
        "lines": [],
    }
    if old_s and new_s:
        return {**base, "status": "changed", "changes": diff_lines(old_s.lines, new_s.lines)}
    if new_s:
        return {**base, "status": "added", "lines": new_s.lines}
    return {**base, "status": "deleted", "lines": old_s.lines}


# ---------- 슬라이드 짝짓기 ----------

def pair_slides(old: list[Slide], new: list[Slide]) -> list[tuple]:
    """장 수가 같으면 같은 번호끼리, 다르면 제목이 비슷한 것끼리 짝짓는다."""
    if len(old) == len(new):
        return list(zip(old, new))
    pairs = align(old, new, slide_similarity, SLIDE_MATCH_MIN)
    return [(old[i] if i is not None else None, new[j] if j is not None else None) for i, j in pairs]


def slide_similarity(a: Slide, b: Slide) -> float:
    if a.title and b.title:
        return similarity(a.title, b.title)
    text_a = " ".join(a.lines)[:SLIDE_TEXT_LIMIT]
    text_b = " ".join(b.lines)[:SLIDE_TEXT_LIMIT]
    return similarity(text_a, text_b)


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def align(old: list, new: list, sim, min_score: float) -> list[tuple]:
    """순서를 지키면서 유사도 합이 가장 큰 짝을 찾는다.

    돌려주는 값: (old 번호 또는 None, new 번호 또는 None) 목록, 순서대로.
    """
    n, m = len(old), len(new)
    score = [[0.0] * (m + 1) for _ in range(n + 1)]
    pair_sim = {}
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            s = sim(old[i - 1], new[j - 1])
            pair_sim[i, j] = s
            diagonal = score[i - 1][j - 1] + s if s >= min_score else -1.0
            score[i][j] = max(score[i - 1][j], score[i][j - 1], diagonal)
    return backtrack(score, pair_sim, min_score, n, m)


def backtrack(score, pair_sim, min_score, n, m) -> list[tuple]:
    result = []
    i, j = n, m
    while i > 0 or j > 0:
        s = pair_sim.get((i, j), 0.0)
        if i > 0 and j > 0 and s >= min_score and score[i][j] == score[i - 1][j - 1] + s:
            result.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i > 0 and (j == 0 or score[i][j] == score[i - 1][j]):
            result.append((i - 1, None))
            i -= 1
        else:
            result.append((None, j - 1))
            j -= 1
    result.reverse()
    return result


# ---------- 줄 비교 ----------

def diff_lines(old_lines: list[str], new_lines: list[str]) -> list[dict]:
    """같은 줄은 건너뛰고, 바뀐 부분만 변경 건으로 만든다."""
    changes = []
    matcher = SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            changes.extend(diff_block(old_lines[i1:i2], new_lines[j1:j2]))
    return changes


def diff_block(old_block: list[str], new_block: list[str]) -> list[dict]:
    """바뀐 덩어리 안에서 비슷한 줄끼리 짝짓는다. 짝이 없으면 추가/삭제."""
    changes = []
    for i, j in align(old_block, new_block, line_similarity, LINE_MATCH_MIN):
        old_text = old_block[i] if i is not None else ""
        new_text = new_block[j] if j is not None else ""
        changes.append(make_change(old_text, new_text))
    return changes


def make_change(old_text: str, new_text: str) -> dict:
    old_segments, new_segments = char_diff(old_text, new_text)
    return {
        "type": change_type(old_text, new_text),
        "old_text": old_text,
        "new_text": new_text,
        "old": old_segments,
        "new": new_segments,
    }


def line_similarity(a: str, b: str) -> float:
    """숫자만 다른 줄(표의 숫자 칸 포함)은 같은 줄로 본다."""
    return 1.0 if skeleton(a) == skeleton(b) else similarity(a, b)


def change_type(old_text: str, new_text: str) -> str:
    """숫자만 바뀌었으면 'number', 글자가 바뀌었으면 'sentence'.

    한쪽이 비어 있으면(줄 추가·삭제) 남은 줄이 숫자뿐일 때 'number'.
    """
    if not old_text or not new_text:
        return "number" if is_number_only(old_text or new_text) else "sentence"
    return "number" if skeleton(old_text) == skeleton(new_text) else "sentence"


def is_number_only(text: str) -> bool:
    return NUMBER_ONLY_RE.fullmatch(skeleton(text)) is not None


def skeleton(text: str) -> str:
    """숫자를 '#'으로 바꾼 뼈대."""
    return NUMBER_RE.sub("#", text)


# ---------- 글자 비교 (강조 표시용) ----------

def char_diff(old_text: str, new_text: str) -> tuple[list, list]:
    """이전/이후 글을 [종류, 글자] 조각으로 나눈다. 종류: same, del, ins."""
    old_tokens = TOKEN_RE.findall(old_text)
    new_tokens = TOKEN_RE.findall(new_text)
    old_segments, new_segments = [], []
    matcher = SequenceMatcher(None, old_tokens, new_tokens, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        old_part = "".join(old_tokens[i1:i2])
        new_part = "".join(new_tokens[j1:j2])
        if tag == "equal":
            add_segment(old_segments, "same", old_part)
            add_segment(new_segments, "same", new_part)
        else:
            add_segment(old_segments, "del", old_part)
            add_segment(new_segments, "ins", new_part)
    return old_segments, new_segments


def add_segment(segments: list, kind: str, text: str) -> None:
    """같은 종류가 이어지면 합친다."""
    if not text:
        return
    if segments and segments[-1][0] == kind:
        segments[-1][1] += text
    else:
        segments.append([kind, text])
