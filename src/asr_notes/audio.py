from __future__ import annotations

import subprocess
from pathlib import Path

from pydantic import BaseModel, Field


class AudioAsset(BaseModel):
    id: str
    path: Path
    sha256: str
    duration_ms: int = Field(gt=0)


class AudioChunk(BaseModel):
    recording_id: str
    chunk_id: str
    source: Path
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)


def plan_chunks(asset: AudioAsset, max_minutes: int) -> list[AudioChunk]:
    if max_minutes <= 0:
        raise ValueError("max_minutes must be positive")
    chunk_size_ms = max_minutes * 60_000
    return [
        AudioChunk(
            recording_id=asset.id,
            chunk_id=f"{asset.id}-c{index:04d}",
            source=asset.path,
            start_ms=start_ms,
            end_ms=min(start_ms + chunk_size_ms, asset.duration_ms),
        )
        for index, start_ms in enumerate(
            range(0, asset.duration_ms, chunk_size_ms), start=1
        )
    ]


def extract_chunk(chunk: AudioChunk, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    duration_ms = chunk.end_ms - chunk.start_ms
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{chunk.start_ms / 1000:.3f}",
            "-t",
            f"{duration_ms / 1000:.3f}",
            "-i",
            str(chunk.source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(output_path),
        ],
        check=True,
    )

