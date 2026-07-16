from pathlib import Path

from asr_notes.asr_client import RequestBudget
from asr_notes.transcribe import transcribe_chunk


class FakeClient:
    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, path: Path) -> dict:
        self.calls += 1
        return {
            "text": "你好",
            "segments": [
                {"id": "seg_001", "start": 1.0, "end": 2.0, "speaker": "A", "text": "你好"}
            ],
            "usage": {"type": "duration", "seconds": 3},
        }


def test_completed_raw_response_is_not_requested_twice(tmp_path: Path) -> None:
    client = FakeClient()
    audio = tmp_path / "chunk.wav"
    audio.write_bytes(b"audio")
    budget = RequestBudget(limit=1)

    first = transcribe_chunk(
        "r0001", "r0001-c0001", audio, 10_000, tmp_path, client, budget
    )
    second = transcribe_chunk(
        "r0001", "r0001-c0001", audio, 10_000, tmp_path, client, budget
    )

    assert first == second
    assert client.calls == 1
    assert budget.used == 1
    assert first[0].start_ms == 11_000
    assert first[0].end_ms == 12_000
    assert first[0].speaker_id == "A"
    assert (tmp_path / "transcripts" / "raw" / "r0001-c0001.json").exists()
