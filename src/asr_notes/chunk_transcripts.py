from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field

from asr_notes.asr_client import RequestBudget
from asr_notes.size_chunks import MAX_CHUNK_BYTES, STRATEGY_VERSION, SizedChunk
from asr_notes.storage import atomic_write_json, read_json


class TranscriptionClient(Protocol):
    model: str

    def transcribe(self, path: Path) -> dict[str, Any]: ...


class ChunkTranscript(BaseModel):
    batch_name: str = Field(min_length=1)
    recording_id: str = Field(min_length=1)
    filename: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    audio_sha256: str = Field(min_length=1)
    asr_model: str = Field(min_length=1)
    strategy_version: str = Field(min_length=1)
    text: str = Field(min_length=1)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _response_text(raw: dict[str, Any]) -> str:
    choices = raw.get("choices", [])
    content = choices[0].get("message", {}).get("content") if choices else None
    if not isinstance(content, str) or not content.strip():
        raise ValueError("MiMo ASR returned no transcript text")
    return content.strip()


def transcribe_sized_chunk(
    batch_name: str,
    filename: str,
    chunk: SizedChunk,
    transcript_dir: Path,
    client: TranscriptionClient,
    budget: RequestBudget,
    *,
    strategy_version: str = STRATEGY_VERSION,
) -> ChunkTranscript:
    size = chunk.path.stat().st_size
    if size > MAX_CHUNK_BYTES:
        raise ValueError(
            f"{chunk.chunk_id} exceeds the 6.5 MiB upload safety limit"
        )
    audio_sha256 = _sha256(chunk.path)
    identity = {
        "batch_name": batch_name,
        "recording_id": chunk.recording_id,
        "filename": filename,
        "chunk_id": chunk.chunk_id,
        "start_ms": chunk.start_ms,
        "end_ms": chunk.end_ms,
        "audio_sha256": audio_sha256,
        "asr_model": client.model,
        "strategy_version": strategy_version,
    }
    output_path = transcript_dir / f"{chunk.chunk_id}.json"
    if output_path.exists():
        cached = ChunkTranscript.model_validate(read_json(output_path))
        if cached.model_dump(exclude={"text"}) == identity:
            return cached
    budget.consume()
    raw = client.transcribe(chunk.path)
    result = ChunkTranscript(**identity, text=_response_text(raw))
    atomic_write_json(output_path, result.model_dump(mode="json"))
    return result
