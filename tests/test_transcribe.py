from pathlib import Path

from asr_notes.asr_client import RequestBudget
from asr_notes.audio import AudioAsset
from asr_notes.transcribe import transcribe_chunk, transcribe_recording


class FakeClient:
    def __init__(self, model: str = "asr-v1") -> None:
        self.calls = 0
        self.model = model

    def transcribe(self, path: Path) -> dict:
        self.calls += 1
        return {
            "choices": [{"message": {"role": "assistant", "content": "你好"}}],
        }


def test_completed_raw_response_is_not_requested_twice(tmp_path: Path) -> None:
    client = FakeClient()
    audio = tmp_path / "chunk.wav"
    audio.write_bytes(b"audio")
    budget = RequestBudget(limit=1)

    first = transcribe_chunk(
        "r0001", "r0001-c0001", audio, 10_000, 300_000, tmp_path, client, budget
    )
    second = transcribe_chunk(
        "r0001", "r0001-c0001", audio, 10_000, 300_000, tmp_path, client, budget
    )

    assert first == second
    assert client.calls == 1
    assert budget.used == 1
    assert first[0].start_ms == 10_000
    assert first[0].end_ms == 310_000
    assert first[0].speaker_id == "UNKNOWN"
    assert (tmp_path / "transcripts" / "raw" / "r0001-c0001.json").exists()


def test_complete_recording_is_sent_once_and_reuses_cache(tmp_path: Path) -> None:
    client = FakeClient()
    audio = tmp_path / "meeting.mp3"
    audio.write_bytes(b"whole recording")
    asset = AudioAsset(id="r-abc", path=audio, sha256="abc", duration_ms=7_200_000)
    budget = RequestBudget(limit=2)

    first = transcribe_recording(asset, tmp_path, client, budget)
    second = transcribe_recording(asset, tmp_path, client, budget)

    assert first == second
    assert client.calls == 1
    assert budget.used == 1
    assert first[0].chunk_id == "r-abc-whole"
    assert first[0].start_ms == 0
    assert first[0].end_ms == 7_200_000
    assert (tmp_path / "transcripts" / "raw" / "r-abc.json").exists()
    assert (tmp_path / "transcripts" / "raw" / "r-abc.meta.json").exists()


def test_complete_recording_cache_invalidates_when_model_changes(tmp_path: Path) -> None:
    audio = tmp_path / "meeting.mp3"
    audio.write_bytes(b"whole recording")
    asset = AudioAsset(id="r-abc", path=audio, sha256="abc", duration_ms=1_000)
    budget = RequestBudget(limit=2)

    transcribe_recording(asset, tmp_path, FakeClient("asr-v1"), budget)
    second = FakeClient("asr-v2")
    transcribe_recording(asset, tmp_path, second, budget)

    assert second.calls == 1
    assert budget.used == 2
