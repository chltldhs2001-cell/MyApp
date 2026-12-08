"""SQLite 연결, 테이블 생성, 기본 규칙 입력."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

def default_db_path() -> Path:
    """DB 파일 위치. 버셀에서는 쓰기 가능한 /tmp를 쓴다 (서버가 다시 뜨면 초기화됨)."""
    if os.environ.get("VERCEL"):
        return Path("/tmp/app.db")
    return Path(__file__).resolve().parent.parent / "data" / "app.db"


DB_PATH = default_db_path()

# 스키마 버전 (PRAGMA user_version). 0이면 첫 실행이다.
SCHEMA_VERSION = 1

# 첫 실행 시 넣는 기본 규칙 4개 (PRD F4)
# rule_key: 자동 규칙이 어떤 코드로 동작하는지 가리킨다. AI 규칙은 None.
DEFAULT_RULES = [
    {
        "rule_key": "sentence_length",
        "name": "문장 길이",
        "kind": "auto",
        "description": "한 문장이 너무 길다 (A4 기준 4줄 이상).",
        "threshold": 180,
    },
    {
        "rule_key": "euro",
        "name": "\"으로\" 표현",
        "kind": "auto",
        "description": "\"~으로\"라는 표현을 쓰지 않는다.",
        "threshold": None,
    },
    {
        "rule_key": None,
        "name": "주어·서술어 호응",
        "kind": "ai",
        "description": "문장의 주어와 서술어가 서로 맞아야 한다.",
        "threshold": None,
    },
    {
        "rule_key": None,
        "name": "문단 주제 일관성",
        "kind": "ai",
        "description": "한 문단 안에서 주제가 갑자기 바뀌지 않아야 한다.",
        "threshold": None,
    },
]

CREATE_RULES_SQL = """
CREATE TABLE IF NOT EXISTS rules (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_key    TEXT UNIQUE,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('auto', 'ai')),
    description TEXT NOT NULL,
    threshold   INTEGER,
    enabled     INTEGER NOT NULL DEFAULT 1
)
"""


@contextmanager
def connect(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """DB에 연결한다. 끝나면 커밋하고 닫는다 (오류 시 롤백).

    db_path를 안 주면 호출할 때의 DB_PATH를 쓴다 (테스트에서 바꿀 수 있게).
    """
    db_path = db_path or DB_PATH
    db_path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not db_path.exists()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            # 파일이 지워졌으면(버셀 /tmp 등) 테이블과 기본 규칙을 다시 만든다
            if is_new:
                ensure_schema(conn)
            yield conn
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    """테이블을 만들고, 첫 실행이면 기본 규칙을 넣는다."""
    with connect(db_path) as conn:
        ensure_schema(conn)


def ensure_schema(conn: sqlite3.Connection) -> None:
    """테이블이 없으면 만들고, 첫 실행이면 기본 규칙을 넣는다."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.execute(CREATE_RULES_SQL)
    if version == 0:
        insert_default_rules(conn)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def insert_default_rules(conn: sqlite3.Connection) -> None:
    """기본 규칙 4개를 넣는다."""
    conn.executemany(
        "INSERT INTO rules (rule_key, name, kind, description, threshold, enabled) "
        "VALUES (:rule_key, :name, :kind, :description, :threshold, 1)",
        DEFAULT_RULES,
    )


def list_rules(db_path: Path | None = None) -> list[dict]:
    """규칙 목록을 id 순서로 돌려준다."""
    with connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM rules ORDER BY id").fetchall()
    return [row_to_rule(row) for row in rows]


def get_rule(rule_id: int, db_path: Path | None = None) -> dict | None:
    """규칙 하나. 없으면 None."""
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM rules WHERE id = ?", (rule_id,)).fetchone()
    return row_to_rule(row) if row else None


def add_ai_rule(name: str, description: str, db_path: Path | None = None) -> dict:
    """새 규칙을 넣는다. 새 규칙은 항상 AI 종류다 (PRD F4)."""
    with connect(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO rules (name, kind, description, enabled) VALUES (?, 'ai', ?, 1)",
            (name, description),
        )
        rule_id = cursor.lastrowid
    return get_rule(rule_id, db_path)


def update_rule(rule_id: int, name: str, description: str, threshold: int | None,
                db_path: Path | None = None) -> dict | None:
    """이름·설명·기준값을 고친다. 없는 규칙이면 None."""
    with connect(db_path) as conn:
        cursor = conn.execute(
            "UPDATE rules SET name = ?, description = ?, threshold = ? WHERE id = ?",
            (name, description, threshold, rule_id),
        )
    return get_rule(rule_id, db_path) if cursor.rowcount else None


def set_enabled(rule_id: int, enabled: bool, db_path: Path | None = None) -> dict | None:
    """켜기/끄기. 없는 규칙이면 None."""
    with connect(db_path) as conn:
        cursor = conn.execute("UPDATE rules SET enabled = ? WHERE id = ?", (int(enabled), rule_id))
    return get_rule(rule_id, db_path) if cursor.rowcount else None


def delete_rule(rule_id: int, db_path: Path | None = None) -> bool:
    """규칙을 지운다. 지웠으면 True."""
    with connect(db_path) as conn:
        cursor = conn.execute("DELETE FROM rules WHERE id = ?", (rule_id,))
    return cursor.rowcount > 0


def row_to_rule(row: sqlite3.Row) -> dict:
    """DB 행을 응답용 dict로 바꾼다."""
    rule = dict(row)
    rule["enabled"] = bool(rule["enabled"])
    return rule
