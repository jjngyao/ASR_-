from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from asr_notes.asr_client import RequestBudget
from asr_notes.models import TranscriptSegment
from asr_notes.storage import atomic_write_json, read_json


class TranscriptionClient(Protocol):
    def transcribe(self, path: Path) -> dict[str, Any]: ...


def normalize_response(
    recording_id: str,
    chunk_id: str,
    offset_ms: int,
    raw: dict[str, Any],
) -> list[TranscriptSegment]:
    return [
        TranscriptSegment(
            recording_id=recording_id,
            chunk_id=chunk_id,
            segment_id=f"{chunk_id}-s{index:04d}",
            start_ms=offset_ms + round(segment["start"] * 1000),
            end_ms=offset_ms + round(segment["end"] * 1000),
            speaker_id=segment.get("speaker", "UNKNOWN"),
            text_raw=segment["text"].strip(),
            confidence=segment.get("confidence"),
        )
        for index, segment in enumerate(raw.get("segments", []), start=1)
    ]


def transcribe_chunk(
    recording_id: str,
    chunk_id: str,
    audio_path: Path,
    offset_ms: int,
    workspace: Path,
    client: TranscriptionClient,
    budget: RequestBudget,
) -> list[TranscriptSegment]:
    raw_path = workspace / "transcripts" / "raw" / f"{chunk_id}.json"
    if raw_path.exists():
        raw = read_json(raw_path)
    else:
        budget.consume()
        raw = client.transcribe(audio_path)
        atomic_write_json(raw_path, raw)
    return normalize_response(recording_id, chunk_id, offset_ms, raw)
