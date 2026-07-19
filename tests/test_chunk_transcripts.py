from pathlib import Path
from threading import Lock
from time import sleep

import pytest

from asr_notes.asr_client import RequestBudget
from asr_notes.chunk_transcripts import (
    ChunkTranscriptionTask,
    transcribe_chunk_batch,
    transcribe_sized_chunk,
)
from asr_notes.size_chunks import MAX_CHUNK_BYTES, STRATEGY_VERSION, SizedChunk


class FakeClient:
    def __init__(self, model: str = "mimo-v2.5-asr") -> None:
        self.model = model
        self.calls = 0

    def transcribe(self, path: Path) -> dict:
        self.calls += 1
        return {"choices": [{"message": {"content": f"转写-{path.name}"}}]}


def make_chunk(tmp_path: Path, content: bytes = b"audio") -> SizedChunk:
    path = tmp_path / "chunks" / "r-1-c0001.mp3"
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    return SizedChunk(
        recording_id="r-1",
        chunk_id="r-1-c0001",
        source=tmp_path / "source.mp3",
        path=path,
        start_ms=0,
        end_ms=100_000,
    )


def test_chunk_transcript_contains_auditable_identity(tmp_path: Path) -> None:
    chunk = make_chunk(tmp_path)
    client = FakeClient()

    result = transcribe_sized_chunk(
        "7.11-7.12",
        "recording.mp3",
        chunk,
        tmp_path / "docs",
        client,
        RequestBudget(2),
    )

    assert result.batch_name == "7.11-7.12"
    assert result.recording_id == "r-1"
    assert result.filename == "recording.mp3"
    assert result.chunk_id == "r-1-c0001"
    assert (result.start_ms, result.end_ms) == (0, 100_000)
    assert result.audio_sha256
    assert result.asr_model == "mimo-v2.5-asr"
    assert result.strategy_version == STRATEGY_VERSION
    assert result.text == "转写-r-1-c0001.mp3"
    assert (tmp_path / "docs" / "r-1-c0001.json").exists()


def test_identical_chunk_reuses_transcript_cache(tmp_path: Path) -> None:
    chunk = make_chunk(tmp_path)
    client = FakeClient()
    budget = RequestBudget(2)

    first = transcribe_sized_chunk(
        "batch", "one.mp3", chunk, tmp_path / "docs", client, budget
    )
    second = transcribe_sized_chunk(
        "batch", "one.mp3", chunk, tmp_path / "docs", client, budget
    )

    assert first == second
    assert client.calls == 1
    assert budget.used == 1


def test_model_change_invalidates_transcript_cache(tmp_path: Path) -> None:
    chunk = make_chunk(tmp_path)
    budget = RequestBudget(2)
    transcribe_sized_chunk(
        "batch", "one.mp3", chunk, tmp_path / "docs", FakeClient("asr-v1"), budget
    )
    new_client = FakeClient("asr-v2")

    result = transcribe_sized_chunk(
        "batch", "one.mp3", chunk, tmp_path / "docs", new_client, budget
    )

    assert new_client.calls == 1
    assert result.asr_model == "asr-v2"


def test_oversized_chunk_is_rejected_before_request(tmp_path: Path) -> None:
    chunk = make_chunk(tmp_path, b"x" * (MAX_CHUNK_BYTES + 1))
    client = FakeClient()
    budget = RequestBudget(1)

    with pytest.raises(ValueError, match="6.5 MiB"):
        transcribe_sized_chunk(
            "batch", "one.mp3", chunk, tmp_path / "docs", client, budget
        )

    assert client.calls == 0
    assert budget.used == 0


def test_empty_asr_response_is_saved_as_reviewable_empty_audio(tmp_path: Path) -> None:
    chunk = make_chunk(tmp_path)

    class EmptyClient(FakeClient):
        def transcribe(self, path: Path) -> dict:
            self.calls += 1
            return {"choices": [{"message": {"content": ""}}]}

    result = transcribe_sized_chunk(
        "batch",
        "one.mp3",
        chunk,
        tmp_path / "docs",
        EmptyClient(),
        RequestBudget(1),
    )

    assert result.text == "[该切片无可识别语音]"
    assert result.review_flags == ["MiMo 未返回转写文本，请人工确认该切片是否为空音频"]
    assert (tmp_path / "docs" / "r-1-c0001.json").exists()


def test_chunk_batch_runs_with_bounded_parallelism(tmp_path: Path) -> None:
    lock = Lock()

    class ConcurrentClient(FakeClient):
        def __init__(self) -> None:
            super().__init__()
            self.active = 0
            self.max_active = 0

        def transcribe(self, path: Path) -> dict:
            with lock:
                self.active += 1
                self.max_active = max(self.max_active, self.active)
            sleep(0.05)
            with lock:
                self.active -= 1
            return super().transcribe(path)

    tasks = []
    for index in range(4):
        path = tmp_path / "chunks" / f"r-1-c{index + 1:04d}.mp3"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"audio")
        tasks.append(
            ChunkTranscriptionTask(
                batch_name="batch",
                filename="one.mp3",
                chunk=SizedChunk(
                    recording_id="r-1",
                    chunk_id=path.stem,
                    source=tmp_path / "one.mp3",
                    path=path,
                    start_ms=index * 10_000,
                    end_ms=(index + 1) * 10_000,
                ),
            )
        )
    client = ConcurrentClient()

    result = transcribe_chunk_batch(
        tasks,
        tmp_path / "docs",
        client,
        RequestBudget(10),
        max_workers=3,
    )

    assert len(result.transcripts) == 4
    assert result.errors == []
    assert client.max_active == 3
    assert client.calls == 4
