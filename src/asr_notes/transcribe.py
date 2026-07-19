from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from asr_notes.asr_client import RequestBudget
from asr_notes.audio import AudioAsset
from asr_notes.models import TranscriptSegment
from asr_notes.storage import atomic_write_json, read_json


class TranscriptionClient(Protocol):
    def transcribe(self, path: Path) -> dict[str, Any]: ...


def normalize_response(
    recording_id: str,
    chunk_id: str,
    offset_ms: int,
    raw: dict[str, Any],
    duration_ms: int,
) -> list[TranscriptSegment]:
    choices = raw.get("choices", [])
    content = choices[0].get("message", {}).get("content") if choices else None
    if not isinstance(content, str) or not content.strip():
        raise ValueError("MiMo ASR returned no transcript text")
    return [
        TranscriptSegment(
            recording_id=recording_id,
            chunk_id=chunk_id,
            segment_id=f"{chunk_id}-s0001",
            start_ms=offset_ms,
            end_ms=offset_ms + duration_ms,
            speaker_id="UNKNOWN",
            text_raw=content.strip(),
            confidence=None,
        )
    ]


def transcribe_chunk(
    recording_id: str,
    chunk_id: str,
    audio_path: Path,
    offset_ms: int,
    duration_ms: int,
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
    return normalize_response(recording_id, chunk_id, offset_ms, raw, duration_ms)


def transcribe_recording(
    asset: AudioAsset,
    workspace: Path,
    client: TranscriptionClient,
    budget: RequestBudget,
) -> list[TranscriptSegment]:
    raw_path = workspace / "transcripts" / "raw" / f"{asset.id}.json"
    meta_path = workspace / "transcripts" / "raw" / f"{asset.id}.meta.json"
    cache_identity = {
        "audio_sha256": asset.sha256,
        "model": getattr(client, "model", client.__class__.__name__),
        "strategy": "whole-recording-v1",
    }
    cache_hit = (
        raw_path.exists()
        and meta_path.exists()
        and read_json(meta_path) == cache_identity
    )
    if cache_hit:
        raw = read_json(raw_path)
    else:
        budget.consume()
        raw = client.transcribe(asset.path)
        atomic_write_json(raw_path, raw)
        atomic_write_json(meta_path, cache_identity)
    return normalize_response(
        asset.id,
        f"{asset.id}-whole",
        0,
        raw,
        asset.duration_ms,
    )
