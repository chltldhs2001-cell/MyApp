"""변경 내용 추적(w:ins / w:del)이 들어간 새 워드 파일을 만든다.

- 원본 bytes는 읽기만 하고, 결과는 항상 새 bytes로 돌려준다.
- 본문 문단(document.paragraphs)만 고친다. 표 안 내용은 고치지 않는다.
- 바뀐 단어만 지우고 넣는다 (문장 전체를 지우지 않음). 서식(rPr)은 원래 글자의 것을 따른다.
"""

import copy
import io
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.run import Run

AUTHOR = "AI 제안"
# 단어 단위 비교: 공백 덩어리와 공백 아닌 덩어리
WORD_RE = re.compile(r"\s+|\S+")


@dataclass
class Edit:
    paragraph: int  # document.paragraphs 번호
    start: int      # 문단 글자 안 위치
    end: int
    old: str        # 원문 (위치 확인용)
    new: str


class Tracker:
    """w:id 번호와 작성자·시각을 관리한다."""

    def __init__(self, doc):
        self.next_id = max_change_id(doc) + 1
        self.date = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def element(self, tag: str):
        el = make_element(tag)
        el.set(qn("w:id"), str(self.next_id))
        el.set(qn("w:author"), AUTHOR)
        el.set(qn("w:date"), self.date)
        self.next_id += 1
        return el


def make_element(tag: str):
    return OxmlElement(tag)


def max_change_id(doc) -> int:
    """문서에 이미 있는 w:id 중 가장 큰 값 (겹치지 않게)."""
    ids = [int(v) for v in doc.element.body.xpath(".//@w:id") if str(v).isdigit()]
    return max(ids, default=0)


# ---------- 전체 흐름 ----------

def build_tracked_docx(data: bytes, edits: list[Edit]) -> tuple[bytes, int]:
    """수정본 bytes와 실제로 반영한 건수를 돌려준다. 위치가 안 맞는 건은 건너뛴다."""
    doc = Document(io.BytesIO(data))
    tracker = Tracker(doc)
    applied = 0
    for paragraph_index, group in group_by_paragraph(edits).items():
        if 0 <= paragraph_index < len(doc.paragraphs):
            applied += apply_paragraph_edits(doc.paragraphs[paragraph_index], group, tracker)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue(), applied


def group_by_paragraph(edits: list[Edit]) -> dict[int, list[Edit]]:
    groups: dict[int, list[Edit]] = {}
    for edit in edits:
        groups.setdefault(edit.paragraph, []).append(edit)
    return groups


def apply_paragraph_edits(paragraph, edits: list[Edit], tracker: Tracker) -> int:
    """한 문단의 수정을 뒤에서부터 반영한다 (앞쪽 위치가 바뀌지 않도록). 겹치는 수정은 버린다."""
    text = runs_text(paragraph)
    located = [e for e in (locate(text, e) for e in merge_same_range(edits)) if e is not None]
    located = drop_overlaps(sorted(located, key=lambda e: e.start))
    for edit in reversed(located):
        apply_word_diff(paragraph, edit, tracker)
    return len(located)


def merge_same_range(edits: list[Edit]) -> list[Edit]:
    """같은 글(같은 문단 전체 등)에 걸린 제안 여러 개를 하나로 합친다.

    예: 한 문단에 '800→950'과 '2027→2028' 제안이 따로 오면 둘 다 반영한 글 하나로 만든다.
    서로 같은 단어를 고치는 제안은 앞의 것만 쓴다.
    """
    groups: dict[tuple, list[Edit]] = {}
    for edit in edits:
        groups.setdefault((edit.start, edit.end, edit.old), []).append(edit)
    merged = []
    for group in groups.values():
        first = group[0]
        new = merge_texts(first.old, [e.new for e in group]) if len(group) > 1 else first.new
        merged.append(Edit(first.paragraph, first.start, first.end, first.old, new))
    return merged


def merge_texts(old: str, news: list[str]) -> str:
    """원문 하나에 대한 여러 수정본을 단어 단위로 합친다."""
    old_words = WORD_RE.findall(old)
    patches = []  # (시작 단어, 끝 단어, 바꿀 단어들)
    for new in news:
        new_words = WORD_RE.findall(new)
        for tag, i1, i2, j1, j2 in SequenceMatcher(None, old_words, new_words, autojunk=False).get_opcodes():
            patch = (i1, i2, new_words[j1:j2])
            if tag != "equal" and not any(patches_conflict(patch, p) for p in patches):
                patches.append(patch)
    words = list(old_words)
    for i1, i2, replacement in sorted(patches, key=lambda p: p[0], reverse=True):
        words[i1:i2] = replacement
    return "".join(words)


def patches_conflict(a: tuple, b: tuple) -> bool:
    """두 수정이 같은 단어를 건드리면 충돌. 삽입은 맞닿기만 해도 충돌로 본다."""
    a1, a2, b1, b2 = a[0], a[1], b[0], b[1]
    if a1 < a2 and b1 < b2:
        return a1 < b2 and b1 < a2
    return a1 <= b2 and b1 <= a2


def locate(text: str, edit: Edit) -> Edit | None:
    """편집 위치를 확인한다. 위치가 어긋나면 원문을 다시 찾고, 한 번만 나올 때만 쓴다."""
    if text[edit.start:edit.end] == edit.old:
        return edit
    if text.count(edit.old) == 1:
        start = text.index(edit.old)
        return Edit(edit.paragraph, start, start + len(edit.old), edit.old, edit.new)
    return None


def drop_overlaps(edits: list[Edit]) -> list[Edit]:
    kept = []
    for edit in edits:
        if not kept or edit.start >= kept[-1].end:
            kept.append(edit)
    return kept


def apply_word_diff(paragraph, edit: Edit, tracker: Tracker) -> None:
    """원문과 제안 문장을 단어 단위로 비교해 바뀐 곳만 지우고 넣는다 (뒤에서부터)."""
    old_words = WORD_RE.findall(edit.old)
    new_words = WORD_RE.findall(edit.new)
    opcodes = SequenceMatcher(None, old_words, new_words, autojunk=False).get_opcodes()
    for tag, i1, i2, j1, j2 in reversed(opcodes):
        if tag == "equal":
            continue
        start = edit.start + len("".join(old_words[:i1]))
        end = edit.start + len("".join(old_words[:i2]))
        replace_range(paragraph, start, end, "".join(new_words[j1:j2]), tracker)


# ---------- 문단 안 글자 다루기 ----------

def direct_runs(paragraph) -> list:
    """문단 바로 아래의 w:r 요소들 (이미 w:del/w:ins 안에 들어간 것은 제외)."""
    return list(paragraph._p.r_lst)


def runs_text(paragraph) -> str:
    return "".join(Run(r, paragraph).text for r in direct_runs(paragraph))


def split_run_at(paragraph, pos: int) -> None:
    """글자 위치 pos가 run 경계가 되도록 run을 둘로 나눈다."""
    offset = 0
    for r in direct_runs(paragraph):
        run = Run(r, paragraph)
        text = run.text
        if offset < pos < offset + len(text):
            cut = pos - offset
            right = copy.deepcopy(r)
            r.addnext(right)
            run.text = text[:cut]
            Run(right, paragraph).text = text[cut:]
            return
        offset += len(text)


def runs_in_range(paragraph, start: int, end: int) -> list:
    """[start, end) 안에 완전히 들어가는 run 목록 (경계는 미리 나눠 둔다)."""
    result, offset = [], 0
    for r in direct_runs(paragraph):
        length = len(Run(r, paragraph).text)
        if start <= offset and offset + length <= end and length > 0:
            result.append(r)
        offset += length
    return result


def run_ending_at(paragraph, pos: int):
    """위치 pos에서 끝나는 run (pos=0이면 None)."""
    offset = 0
    for r in direct_runs(paragraph):
        offset += len(Run(r, paragraph).text)
        if offset == pos and pos > 0:
            return r
    return None


def replace_range(paragraph, start: int, end: int, new_text: str, tracker: Tracker) -> None:
    """[start, end) 글자를 삭제 표시하고 그 자리에 new_text를 삽입 표시한다."""
    split_run_at(paragraph, start)
    split_run_at(paragraph, end)
    targets = runs_in_range(paragraph, start, end) if end > start else []
    style_source = targets[0] if targets else (run_ending_at(paragraph, start) or first_run(paragraph))
    anchor = wrap_deleted(targets, tracker) if targets else None
    if new_text:
        insert_added(paragraph, start, anchor, new_text, style_source, tracker)


def first_run(paragraph):
    runs = direct_runs(paragraph)
    return runs[0] if runs else None


def wrap_deleted(runs: list, tracker: Tracker):
    """run들을 w:del로 감싸고 w:t를 w:delText로 바꾼다. 감싼 w:del을 돌려준다."""
    deleted = tracker.element("w:del")
    runs[0].addprevious(deleted)
    for r in runs:
        for t in r.findall(qn("w:t")):
            t.tag = qn("w:delText")
        deleted.append(r)
    return deleted


def insert_added(paragraph, pos: int, anchor, text: str, style_source, tracker: Tracker) -> None:
    """w:ins를 anchor 뒤(없으면 pos 위치)에 넣는다."""
    inserted = tracker.element("w:ins")
    run = make_element("w:r")
    rpr = style_source.find(qn("w:rPr")) if style_source is not None else None
    if rpr is not None:
        run.append(copy.deepcopy(rpr))
    inserted.append(run)
    Run(run, paragraph).text = text
    place_after(paragraph, pos, anchor, inserted)


def place_after(paragraph, pos: int, anchor, element) -> None:
    if anchor is not None:
        anchor.addnext(element)
        return
    before = run_ending_at(paragraph, pos)
    if before is not None:
        before.addnext(element)
        return
    runs = direct_runs(paragraph)
    if runs:
        runs[0].addprevious(element)
    else:
        paragraph._p.append(element)
