from types import SimpleNamespace

from asr_notes.models import StructuredNote
from asr_notes.note_client import NoteClient
from asr_notes.asr_client import RequestBudget


def test_note_client_uses_responses_parse_with_pydantic_schema() -> None:
    calls: list[dict] = []
    parsed = StructuredNote(title="测试", summary=[], items=[], review_flags=[])

    class Responses:
        def parse(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(output_parsed=parsed)

    sdk = SimpleNamespace(responses=Responses())

    result = NoteClient("key", "gpt-5-mini", sdk=sdk).create_note(
        "segment", {"text": "会议文本"}
    )

    assert result == parsed
    assert calls[0]["model"] == "gpt-5-mini"
    assert calls[0]["text_format"] is StructuredNote
    assert calls[0]["store"] is False
    assert "不得虚构" in calls[0]["instructions"]
    assert '"stage": "segment"' in calls[0]["input"]


def test_note_client_consumes_shared_request_budget() -> None:
    parsed = StructuredNote(title="测试", summary=[], items=[], review_flags=[])

    class Responses:
        def parse(self, **kwargs):
            return SimpleNamespace(output_parsed=parsed)

    sdk = SimpleNamespace(responses=Responses())
    budget = RequestBudget(limit=1)

    NoteClient("key", "gpt-5-mini", sdk=sdk, budget=budget).create_note("final", {})

    assert budget.used == 1
