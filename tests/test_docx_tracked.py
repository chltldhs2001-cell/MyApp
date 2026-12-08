"""변경 내용 추적 워드 생성 테스트 (더미 자료만 사용)."""

import io

from docx import Document
from docx.oxml.ns import qn

from app.docx_tracked import AUTHOR, Edit, build_tracked_docx
from tests.dummy_files import build_docx


def paragraph_views(p_element) -> tuple[str, str]:
    """(모두 수락한 글, 모두 거부한 글)."""
    accepted, rejected = [], []
    for child in p_element:
        if child.tag == qn("w:r"):
            text = "".join(t.text or "" for t in child.iter(qn("w:t")))
            accepted.append(text)
            rejected.append(text)
        elif child.tag == qn("w:ins"):
            accepted.append("".join(t.text or "" for t in child.iter(qn("w:t"))))
        elif child.tag == qn("w:del"):
            rejected.append("".join(t.text or "" for t in child.iter(qn("w:delText"))))
    return "".join(accepted), "".join(rejected)


def tracked_paragraph(data: bytes, index: int):
    return Document(io.BytesIO(data)).paragraphs[index]._p


def test_word_level_tracked_change():
    original = build_docx()
    old = "본 건은 경기도 가상시에 물류센터를 개발하는 사업으로 총 사업비는 1,200억원임."
    new = "본 건은 경기도 가상시에 물류센터를 개발하는 사업이며, 총 사업비는 1,200억원임."
    result, applied = build_tracked_docx(original, [Edit(2, 0, len(old), old, new)])
    assert applied == 1
    p = tracked_paragraph(result, 2)
    assert paragraph_views(p) == (new, old)
    dels = p.findall(qn("w:del"))
    assert [d.get(qn("w:author")) for d in dels] == [AUTHOR]
    assert "".join(t.text for t in dels[0].iter(qn("w:delText"))) == "사업으로"  # 바뀐 단어만


def test_edit_across_runs_keeps_bold():
    original = build_docx()
    old = "대주단은 선순위 800억원을 대출함."
    new = "대주단은 선순위 950억원을 대출함."
    result, applied = build_tracked_docx(original, [Edit(3, 0, len(old), old, new)])
    assert applied == 1
    p = tracked_paragraph(result, 3)
    accepted, rejected = paragraph_views(p)
    assert accepted == "대주단은 선순위 950억원을 대출함. 금리는 연 5.5%임."
    assert rejected == "대주단은 선순위 800억원을 대출함. 금리는 연 5.5%임."
    inserted_run = p.find(qn("w:ins")).find(qn("w:r"))
    assert inserted_run.find(qn("w:rPr")).find(qn("w:b")) is not None  # 굵은 글씨 서식 유지


def test_second_sentence_and_original_untouched():
    original = build_docx()
    before = bytes(original)
    text = "임차인 확보 지연 가능성이 있음. 시공사는 책임준공을 확약함."
    start = text.index("시공사는")
    old = "시공사는 책임준공을 확약함."
    new = "시공사가 책임준공을 확약함."
    result, applied = build_tracked_docx(original, [Edit(4, start, start + len(old), old, new)])
    assert applied == 1
    assert paragraph_views(tracked_paragraph(result, 4)) == (text.replace(old, new), text)
    assert original == before  # 원본 bytes는 그대로


def test_mismatched_edit_is_skipped():
    result, applied = build_tracked_docx(build_docx(), [Edit(2, 0, 3, "없는 글", "새 글")])
    assert applied == 0


def test_overlapping_edits_keep_first():
    old = "임차인 확보 지연 가능성이 있음."
    edits = [
        Edit(4, 0, len(old), old, "임차인 확보가 늦어질 수 있음."),
        Edit(4, 0, len(old), old, "다른 제안."),
    ]
    _, applied = build_tracked_docx(build_docx(), edits)
    assert applied == 1
