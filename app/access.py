"""사용 코드: 처음 들어올 때 공용 코드를 확인하고, 맞으면 쿠키로 기억한다.

코드는 환경 변수 ACCESS_CODE로 바꿀 수 있다. 없으면 기본 코드를 쓰며, 저장소에는 기본 코드의 해시만 둔다.
ACCESS_CODE를 빈 값으로 두면 코드 없이 쓴다 (테스트 등).
"""

import hashlib
import hmac
import os

COOKIE_NAME = "access"
COOKIE_MAX_AGE = 30 * 24 * 60 * 60  # 30일
DEFAULT_CODE_HASH = "b5ac8ff9fde613ff3122ffcab1cb500a6a18aa1464ca10d69a0b2e7c690a79d2"
TOKEN_KEY = b"simsa-access-v1"


def code_hash(code: str) -> str:
    return hashlib.sha256(code.strip().encode("utf-8")).hexdigest()


def expected_hash() -> str | None:
    """맞는 코드의 해시. 코드를 쓰지 않으면 None."""
    configured = os.environ.get("ACCESS_CODE")
    if configured is None:
        return DEFAULT_CODE_HASH
    return code_hash(configured) if configured.strip() else None


def required() -> bool:
    return expected_hash() is not None


def check_code(code: str) -> bool:
    expected = expected_hash()
    return expected is None or hmac.compare_digest(code_hash(code), expected)


def cookie_token() -> str:
    """쿠키에 넣을 값. 코드가 바뀌면 값도 바뀌어 다시 입력해야 한다."""
    return hmac.new(TOKEN_KEY, (expected_hash() or "").encode(), hashlib.sha256).hexdigest()


def has_access(cookie_value: str | None) -> bool:
    if not required():
        return True
    return bool(cookie_value) and hmac.compare_digest(cookie_value, cookie_token())


# ---------- 규칙 수정·삭제 비밀번호 ----------
# 환경 변수 DELETE_PASSWORD로 바꿀 수 있다 (수정에도 같은 비밀번호). 없으면 기본 비밀번호(해시만 저장).

DEFAULT_DELETE_HASH = "b5ac8ff9fde613ff3122ffcab1cb500a6a18aa1464ca10d69a0b2e7c690a79d2"


def check_rule_password(password: str | None) -> bool:
    if password is None:
        return False
    configured = os.environ.get("DELETE_PASSWORD", "").strip()
    expected = code_hash(configured) if configured else DEFAULT_DELETE_HASH
    return hmac.compare_digest(code_hash(password), expected)
