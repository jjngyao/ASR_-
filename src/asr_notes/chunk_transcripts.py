from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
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
    review_flags: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class ChunkTranscriptionTask:
    batch_name: str
    filename: str
    chunk: SizedChunk


@dataclass(frozen=True)
class ChunkBatchResult:
    transcripts: list[ChunkTranscript]
    errors: list[dict[str, str]]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _response_text(raw: dict[str, Any]) -> tuple[str, list[str]]:
    choices = raw.get("choices", [])
    content = choices[0].get("message", {}).get("content") if choices else None
    if not isinstance(content, str) or not content.strip():
        return (
            "[该切片无可识别语音]",
            ["MiMo 未返回转写文本，请人工确认该切片是否为空音频"],
        )
    return content.strip(), []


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
        if cached.model_dump(exclude={"text", "review_flags"}) == identity:
            return cached
    budget.consume()
    raw = client.transcribe(chunk.path)
    text, review_flags = _response_text(raw)
    result = ChunkTranscript(**identity, text=text, review_flags=review_flags)
    atomic_write_json(output_path, result.model_dump(mode="json"))
    return result


def transcribe_chunk_batch(
    tasks: list[ChunkTranscriptionTask],
    transcript_dir: Path,
    client: TranscriptionClient,
    budget: RequestBudget,
    *,
    max_workers: int = 3,
) -> ChunkBatchResult:
    if max_workers <= 0:
        raise ValueError("max_workers must be positive")
    transcripts: list[ChunkTranscript] = []
    errors: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(
                transcribe_sized_chunk,
                task.batch_name,
                task.filename,
                task.chunk,
                transcript_dir,
                client,
                budget,
            ): task
            for task in tasks
        }
        for future in as_completed(futures):
            task = futures[future]
            try:
                transcripts.append(future.result())
            except Exception as error:
                errors.append(
                    {
                        "recording_id": task.chunk.recording_id,
                        "filename": task.filename,
                        "chunk_id": task.chunk.chunk_id,
                        "error_type": type(error).__name__,
                        "message": str(error)[:500],
                    }
                )
    transcripts.sort(key=lambda item: (item.recording_id, item.start_ms, item.chunk_id))
    errors.sort(key=lambda item: (item["recording_id"], item["chunk_id"]))
    return ChunkBatchResult(transcripts=transcripts, errors=errors)
