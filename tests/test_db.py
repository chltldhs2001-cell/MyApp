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


def test_missing_file_is_recreated_without_init(tmp_path):
    # 버셀처럼 DB 파일이 사라져도 첫 조회에서 기본 규칙이 다시 생긴다
    path = tmp_path / "gone.db"
    assert len(db.list_rules(path)) == 4


def test_vercel_uses_tmp(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    assert db.default_db_path().as_posix() == "/tmp/app.db"
    monkeypatch.delenv("VERCEL")
    assert db.default_db_path().name == "app.db"
    assert db.default_db_path().parent.name == "data"
