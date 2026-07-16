from pathlib import Path
from types import SimpleNamespace

import pytest

from asr_notes.asr_client import AsrClient, BudgetExceeded, RequestBudget


class FakeResponse:
    def model_dump(self, mode: str) -> dict:
        assert mode == "json"
        return {"text": "你好", "segments": []}


def test_asr_client_uses_diarized_json_and_server_chunking(tmp_path: Path) -> None:
    calls: list[dict] = []

    class Transcriptions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return FakeResponse()

    sdk = SimpleNamespace(audio=SimpleNamespace(transcriptions=Transcriptions()))
    audio_path = tmp_path / "chunk.wav"
    audio_path.write_bytes(b"audio")

    result = AsrClient(api_key="test", model="gpt-4o-transcribe-diarize", sdk=sdk).transcribe(
        audio_path
    )

    assert result["text"] == "你好"
    assert calls[0]["model"] == "gpt-4o-transcribe-diarize"
    assert calls[0]["response_format"] == "diarized_json"
    assert calls[0]["chunking_strategy"] == "auto"
    assert calls[0]["language"] == "zh"


class StatusError(Exception):
    def __init__(self, status_code: int):
        self.status_code = status_code


def test_asr_client_retries_429_then_succeeds(tmp_path: Path) -> None:
    attempts = 0
    sleeps: list[float] = []

    class Transcriptions:
        def create(self, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise StatusError(429)
            return FakeResponse()

    sdk = SimpleNamespace(audio=SimpleNamespace(transcriptions=Transcriptions()))
    path = tmp_path / "chunk.wav"
    path.write_bytes(b"audio")

    AsrClient("test", "model", sdk=sdk, sleep=sleeps.append).transcribe(path)

    assert attempts == 3
    assert sleeps == [1.0, 2.0]


def test_asr_client_does_not_retry_authentication_error(tmp_path: Path) -> None:
    attempts = 0

    class Transcriptions:
        def create(self, **kwargs):
            nonlocal attempts
            attempts += 1
            raise StatusError(401)

    sdk = SimpleNamespace(audio=SimpleNamespace(transcriptions=Transcriptions()))
    path = tmp_path / "chunk.wav"
    path.write_bytes(b"audio")

    with pytest.raises(StatusError):
        AsrClient("test", "model", sdk=sdk, sleep=lambda _: None).transcribe(path)
    assert attempts == 1


def test_request_budget_stops_before_excess_call() -> None:
    budget = RequestBudget(limit=1)
    budget.consume()

    with pytest.raises(BudgetExceeded, match="request budget exhausted"):
        budget.consume()

