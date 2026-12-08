"""ai.py 테스트. 실제 API는 부르지 않고 가짜 클라이언트를 쓴다."""

import json
from types import SimpleNamespace

import pytest

from app import ai, style_check

AI_RULE = {"id": 3, "rule_key": None, "name": "주어·서술어 호응", "kind": "ai",
           "description": "주어와 서술어가 맞아야 한다.", "threshold": None, "enabled": True}
AUTO_RULE = {"id": 1, "rule_key": "sentence_length", "name": "문장 길이", "kind": "auto",
             "description": "", "threshold": 180, "enabled": True}


class FakeClient:
    """client.beta.messages.create만 흉내 낸다."""

    def __init__(self, payload=None, stop_reason="end_turn", error=None):
        self.calls = []
        self.payload, self.stop_reason, self.error = payload, stop_reason, error
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        text = json.dumps(self.payload, ensure_ascii=False)
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=text)],
        )


def paragraphs():
    return style_check.paragraphs_from_text("본 건의 특징은 담보가 충분함. 금리는 5%임.")


def test_ai_issues_are_mapped_to_sentences():
    client = FakeClient({"issues": [
        {"rule_id": 3, "sentence_id": "p0s0", "suggestion": "본 건은 담보가 충분함."},
        {"rule_id": 99, "sentence_id": "p0s0", "suggestion": "없는 규칙"},
        {"rule_id": 3, "sentence_id": "p9s9", "suggestion": "없는 문장"},
        {"rule_id": 3, "sentence_id": "p0s1", "suggestion": "금리는 5%임."},  # 원문과 같음
    ]})
    issues = ai.check_style_ai(paragraphs(), [AUTO_RULE, AI_RULE], client=client)
    assert len(issues) == 1
    assert issues[0]["original"] == "본 건의 특징은 담보가 충분함."
    assert issues[0]["suggestion"] == "본 건은 담보가 충분함."
    assert issues[0]["kind"] == "ai"


def test_request_shape():
    client = FakeClient({"issues": []})
    ai.check_style_ai(paragraphs(), [AI_RULE], client=client)
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["fallbacks"] == "default"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert "[규칙 3] 주어·서술어 호응" in call["messages"][0]["content"]
    assert "(p0s1) 금리는 5%임." in call["messages"][0]["content"]


def test_no_ai_rules_means_no_call():
    client = FakeClient({"issues": []})
    assert ai.check_style_ai(paragraphs(), [AUTO_RULE, dict(AI_RULE, enabled=False)], client=client) == []
    assert client.calls == []


def test_refusal_is_error():
    with pytest.raises(ai.AiError):
        ai.check_style_ai(paragraphs(), [AI_RULE], client=FakeClient({"issues": []}, stop_reason="refusal"))


def test_exception_is_error():
    with pytest.raises(ai.AiError):
        ai.check_style_ai(paragraphs(), [AI_RULE], client=FakeClient(error=RuntimeError("no key")))


def test_bad_shape_is_error():
    with pytest.raises(ai.AiError):
        ai.check_style_ai(paragraphs(), [AI_RULE], client=FakeClient({"wrong": 1}))
