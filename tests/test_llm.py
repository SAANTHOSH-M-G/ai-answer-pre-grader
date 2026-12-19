import json

import pytest

import llm


class FakeResponse:
    def __init__(self, content):
        self._content = content

    def raise_for_status(self):
        pass

    def json(self):
        return {"message": {"content": self._content}}


@pytest.mark.parametrize(
    "value, expected",
    [(1, 1), ("2", 2), ("Q3", 3), ("Question 4", 4), (5.0, 5), ("none", None), (None, None)],
)
def test_question_number(value, expected):
    assert llm.question_number(value) == expected


def test_parses_json_after_think_block(monkeypatch):
    monkeypatch.setattr(
        llm.requests, "post",
        lambda *a, **k: FakeResponse('<think>hmm</think>\n{"ok": true}'),
    )
    assert llm.chat_json("hi") == {"ok": True}


def test_retries_then_succeeds(monkeypatch):
    replies = iter(["not json", json.dumps({"ok": 1})])
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: FakeResponse(next(replies)))
    assert llm.chat_json("hi") == {"ok": 1}


def test_gives_up_with_llm_error(monkeypatch):
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: FakeResponse("never json"))
    with pytest.raises(llm.LLMError):
        llm.chat_json("hi")


def test_connection_failure_is_llm_error(monkeypatch):
    def boom(*a, **k):
        raise llm.requests.ConnectionError("refused")

    monkeypatch.setattr(llm.requests, "post", boom)
    with pytest.raises(llm.LLMError, match="Ollama"):
        llm.chat_json("hi")


def test_join_reasons():
    assert llm.join_reasons("fine", ["Low OCR confidence."]) == "fine. Low OCR confidence."
    assert llm.join_reasons("", ["A", "B."]) == "A. B."
