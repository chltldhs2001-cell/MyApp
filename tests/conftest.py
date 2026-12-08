"""모든 테스트 공통 설정."""

import pytest


@pytest.fixture(autouse=True)
def no_access_code(monkeypatch):
    """기능 테스트는 사용 코드 없이 돌린다. 사용 코드 테스트는 test_access.py에서 따로 켠다."""
    monkeypatch.setenv("ACCESS_CODE", "")
