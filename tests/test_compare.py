"""F1 비교 로직 테스트 (더미 자료만 사용)."""

from app import compare, extract
from app.extract import Slide
from tests.dummy_files import NEW_DECK, OLD_DECK, build_pptx


def run_dummy_compare():
    old = extract.extract_slides("old.pptx", build_pptx(OLD_DECK))
    new = extract.extract_slides("new.pptx", build_pptx(NEW_DECK))
    return compare.compare_slides(old, new)


def test_dummy_deck_summary():
    summary = run_dummy_compare()["summary"]
    assert summary == {
        "total": 10, "number": 7, "sentence": 3,
        "added_slides": 1, "deleted_slides": 0,
    }


def test_added_slide_is_paired_by_title():
    slides = run_dummy_compare()["slides"]
    added = [s for s in slides if s["status"] == "added"]
    assert [(s["new_no"], s["title"]) for s in added] == [(3, "시장 현황")]
    table = next(s for s in slides if s["title"] == "자금 조달 구조")
    assert (table["old_no"], table["new_no"]) == (3, 4)


def test_table_number_cells_are_number_changes():
    slides = run_dummy_compare()["slides"]
    table = next(s for s in slides if s["title"] == "자금 조달 구조")
    pairs = [(c["old_text"], c["new_text"], c["type"]) for c in table["changes"]]
    assert ("800", "950", "number") in pairs
    assert ("66.7%", "70.4%", "number") in pairs


def test_same_count_pairs_by_number():
    old = [Slide(1, "A", ["가"]), Slide(2, "B", ["나"])]
    new = [Slide(1, "완전히 다른 제목", ["가"]), Slide(2, "B", ["다"])]
    pairs = compare.pair_slides(old, new)
    assert [(a.number, b.number) for a, b in pairs] == [(1, 1), (2, 2)]


def test_deleted_slide():
    old = [Slide(1, "개요", ["가"]), Slide(2, "리스크", ["나"]), Slide(3, "결론", ["다"])]
    new = [Slide(1, "개요", ["가"]), Slide(2, "결론", ["다"])]
    result = compare.compare_slides(old, new)
    assert result["summary"]["deleted_slides"] == 1
    assert result["slides"][0]["status"] == "deleted"
    assert result["slides"][0]["old_no"] == 2


def test_no_changes():
    slides = [Slide(1, "개요", ["가", "나"])]
    result = compare.compare_slides(slides, slides)
    assert result["summary"]["total"] == 0
    assert result["slides"] == []


def test_change_type():
    assert compare.change_type("총 사업비 1,200억원", "총 사업비 1,350억원") == "number"
    assert compare.change_type("담보 가치가 충분함", "담보 가치가 부족함") == "sentence"
    assert compare.change_type("", "70.4%") == "number"
    assert compare.change_type("", "준공 예정: 2028년 6월") == "sentence"


def test_char_diff_keeps_numbers_whole():
    old, new = compare.char_diff("총 사업비 1,200억원", "총 사업비 1,350억원")
    assert old == [["same", "총 사업비 "], ["del", "1,200"], ["same", "억원"]]
    assert new == [["same", "총 사업비 "], ["ins", "1,350"], ["same", "억원"]]
