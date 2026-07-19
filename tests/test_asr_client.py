from pathlib import Path
from types import SimpleNamespace

import pytest

from asr_notes.asr_client import AsrClient, BudgetExceeded, RequestBudget


class FakeResponse:
    def __init__(self, text: str = "你好") -> None:
        self.text = text

    def model_dump(self, mode: str) -> dict:
        assert mode == "json"
        return {
            "id": "chatcmpl-test",
            "model": "mimo-v2.5-asr",
            "choices": [{"message": {"role": "assistant", "content": self.text}}],
        }


def test_asr_client_sends_base64_audio_to_mimo_chat_completions(tmp_path: Path) -> None:
    calls: list[dict] = []

    class Completions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return FakeResponse()

    sdk = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    audio_path = tmp_path / "chunk.wav"
    audio_path.write_bytes(b"audio")

    result = AsrClient(
        api_key="test",
        model="mimo-v2.5-asr",
        base_url="https://api.xiaomimimo.com/v1",
        sdk=sdk,
    ).transcribe(audio_path)

    assert result["choices"][0]["message"]["content"] == "你好"
    call = calls[0]
    assert call["model"] == "mimo-v2.5-asr"
    assert call["extra_body"] == {"asr_options": {"language": "auto"}}
    audio = call["messages"][0]["content"][0]
    assert audio["type"] == "input_audio"
    assert audio["input_audio"]["data"].startswith("data:audio/wav;base64,")


class StatusError(Exception):
    def __init__(self, status_code: int):
        self.status_code = status_code


def test_asr_client_retries_429_then_succeeds(tmp_path: Path) -> None:
    attempts = 0
    sleeps: list[float] = []

    class Completions:
        def create(self, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise StatusError(429)
            return FakeResponse()

    sdk = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    path = tmp_path / "chunk.wav"
    path.write_bytes(b"audio")

    AsrClient("test", "model", "https://example.test/v1", sdk=sdk, sleep=sleeps.append).transcribe(
        path
    )

    assert attempts == 3
    assert sleeps == [1.0, 2.0]


def test_asr_client_returns_valid_empty_transcript_for_upper_layer_review(
    tmp_path: Path,
) -> None:
    class Completions:
        def create(self, **kwargs):
            return FakeResponse("")

    sdk = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    path = tmp_path / "chunk.wav"
    path.write_bytes(b"audio")

    result = AsrClient(
        "test", "model", "https://example.test/v1", sdk=sdk
    ).transcribe(path)

    assert result["choices"][0]["message"]["content"] == ""


def test_asr_client_does_not_retry_authentication_error(tmp_path: Path) -> None:
    attempts = 0

    class Completions:
        def create(self, **kwargs):
            nonlocal attempts
            attempts += 1
            raise StatusError(401)

    sdk = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    path = tmp_path / "chunk.wav"
    path.write_bytes(b"audio")

    with pytest.raises(StatusError):
        AsrClient(
            "test", "model", "https://example.test/v1", sdk=sdk, sleep=lambda _: None
        ).transcribe(path)
    assert attempts == 1


def test_request_budget_stops_before_excess_call() -> None:
    budget = RequestBudget(limit=1)
    budget.consume()

    with pytest.raises(BudgetExceeded, match="request budget exhausted"):
        budget.consume()
