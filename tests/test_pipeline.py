from pathlib import Path

import pytest

from asr_notes.asr_client import BudgetExceeded, RequestBudget
from asr_notes.audio import AudioAsset
from asr_notes.config import Settings
from asr_notes.pipeline import (
    _select_sample_chunks,
    inventory_stage,
    summarize_stage,
    transcribe_stage,
)
from asr_notes.storage import read_json


def make_settings(workspace: Path) -> Settings:
    return Settings(
        workspace=workspace,
        mimo_api_key="mimo-test",
        deepseek_api_key="deepseek-test",
        asr_base_url="https://api.xiaomimimo.com/v1",
        note_base_url="https://api.deepseek.com",
        asr_model="mimo-v2.5-asr",
        note_model="deepseek-v4-pro",
        max_audio_chunk_minutes=5,
        max_api_requests=10,
    )


def test_partial_sample_chunk_gets_unique_cache_id() -> None:
    asset = AudioAsset(
        id="r-abc",
        path=Path("meeting.mp3"),
        sha256="abc",
        duration_ms=60 * 60_000,
    )

    chunks = _select_sample_chunks([asset], max_minutes=15, sample_minutes=20)

    assert len(chunks) == 2
    assert chunks[0].chunk_id == "r-abc-c0001"
    assert chunks[1].chunk_id == "r-abc-c0002-sample300000"
    assert sum(chunk.end_ms - chunk.start_ms for chunk in chunks) == 20 * 60_000


def test_sample_minutes_must_be_positive() -> None:
    with pytest.raises(ValueError, match="sample_minutes must be positive"):
        _select_sample_chunks([], max_minutes=15, sample_minutes=0)


def test_inventory_stage_creates_empty_audio_directory_and_manifest(tmp_path: Path) -> None:
    assets = inventory_stage(tmp_path)

    assert assets == []
    assert (tmp_path / "audio").is_dir()
    assert (tmp_path / "manifests" / "inventory.json").read_text(encoding="utf-8").strip() == "[]"


def test_summarize_rejects_empty_transcripts(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no clean transcripts"):
        summarize_stage(make_settings(tmp_path), {}, RequestBudget(10))


def test_failed_chunk_is_logged_while_later_chunks_continue(monkeypatch, tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    settings = Settings(**{**settings.__dict__, "max_audio_chunk_minutes": 1})
    source = tmp_path / "meeting.mp3"
    source.write_bytes(b"audio")
    asset = AudioAsset(id="r-abc", path=source, sha256="abc", duration_ms=120_000)

    class FakeAsrClient:
        def transcribe(self, path: Path) -> dict:
            if "c0001" in path.name:
                raise ValueError("unsupported audio block")
            return {"segments": [{"start": 0.0, "end": 1.0, "speaker": "A", "text": "第二段成功"}]}

    monkeypatch.setattr("asr_notes.pipeline.AsrClient", lambda *args, **kwargs: FakeAsrClient())
    monkeypatch.setattr(
        "asr_notes.pipeline.extract_chunk",
        lambda chunk, output: (
            output.parent.mkdir(parents=True, exist_ok=True),
            output.write_bytes(b"wav"),
        ),
    )

    result = transcribe_stage(settings, [asset], RequestBudget(10))

    assert [segment.text_clean for segment in result["r-abc"]] == ["第二段成功"]
    errors = read_json(tmp_path / "logs" / "transcription-errors.json")
    assert errors[0]["chunk_id"] == "r-abc-c0001"
    assert errors[0]["error_type"] == "ValueError"


def test_request_budget_exhaustion_stops_batch(monkeypatch, tmp_path: Path) -> None:
    settings = Settings(**{**make_settings(tmp_path).__dict__, "max_audio_chunk_minutes": 1})
    source = tmp_path / "meeting.mp3"
    source.write_bytes(b"audio")
    asset = AudioAsset(id="r-abc", path=source, sha256="abc", duration_ms=120_000)

    class FakeAsrClient:
        def transcribe(self, path: Path) -> dict:
            return {"segments": [{"start": 0, "end": 1, "speaker": "A", "text": "成功"}]}

    monkeypatch.setattr("asr_notes.pipeline.AsrClient", lambda *args, **kwargs: FakeAsrClient())
    monkeypatch.setattr(
        "asr_notes.pipeline.extract_chunk",
        lambda chunk, output: (
            output.parent.mkdir(parents=True, exist_ok=True),
            output.write_bytes(b"wav"),
        ),
    )

    with pytest.raises(BudgetExceeded):
        transcribe_stage(settings, [asset], RequestBudget(1))
