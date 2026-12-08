"""DB 초기화와 기본 규칙 테스트. 임시 DB 파일만 쓴다."""

from app import db


def test_first_run_inserts_four_default_rules(tmp_path):
    path = tmp_path / "test.db"
    db.init_db(path)
    rules = db.list_rules(path)
    assert [r["name"] for r in rules] == [
        "문장 길이",
        "\"으로\" 표현",
        "주어·서술어 호응",
        "문단 주제 일관성",
    ]
    assert [r["kind"] for r in rules] == ["auto", "auto", "ai", "ai"]
    assert rules[0]["threshold"] == 180
    assert all(r["enabled"] is True for r in rules)


def test_second_run_does_not_duplicate(tmp_path):
    path = tmp_path / "test.db"
    db.init_db(path)
    db.init_db(path)
    assert len(db.list_rules(path)) == 4


def test_deleted_rules_are_not_reinserted(tmp_path):
    path = tmp_path / "test.db"
    db.init_db(path)
    with db.connect(path) as conn:
        conn.execute("DELETE FROM rules")
    db.init_db(path)
    assert db.list_rules(path) == []
