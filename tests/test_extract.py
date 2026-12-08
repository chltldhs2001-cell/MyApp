"""텍스트 추출 테스트 (더미 파일만 사용)."""

import pytest

from app import extract
from tests.dummy_files import OLD_DECK, build_pdf, build_pptx


def test_pptx_reads_title_body_table_and_group():
    slides = extract.extract_slides("old.pptx", build_pptx(OLD_DECK))
    assert len(slides) == 5
    assert slides[1].title == "사업 개요"
    assert "총 사업비 1,200억원" in slides[1].lines
    assert ["선순위", "800", "66.7%"] == slides[2].lines[4:7]  # 표 칸
    assert "시공사: 가상건설(주)" in slides[3].lines  # 그룹 안 글상자


def test_pdf_reads_lines_per_page():
    data = build_pdf([["Project Overview", "Total cost 1,200"], ["Risk", "Delay"]])
    slides = extract.extract_slides("deck.PDF", data)
    assert [s.title for s in slides] == ["Project Overview", "Risk"]
    assert slides[0].lines == ["Project Overview", "Total cost 1,200"]


def test_pdf_without_text_is_rejected():
    with pytest.raises(extract.ExtractError) as info:
        extract.extract_slides("scan.pdf", build_pdf([[], []]))
    assert info.value.message == extract.MSG_NO_TEXT_PDF


def test_wrong_format_is_rejected():
    with pytest.raises(extract.ExtractError) as info:
        extract.extract_slides("data.xlsx", b"x")
    assert info.value.message == extract.MSG_BAD_FORMAT


def test_broken_file_is_rejected():
    with pytest.raises(extract.ExtractError) as info:
        extract.extract_slides("broken.pptx", b"not a pptx")
    assert info.value.message == extract.MSG_UNREADABLE


def test_normalize_line_collapses_whitespace():
    assert extract.normalize_line("  총\v사업비\n 1,200 ") == "총 사업비 1,200"
