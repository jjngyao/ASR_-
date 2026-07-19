from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from asr_notes.audio import AudioAsset

MAX_CHUNK_BYTES = int(6.5 * 1024 * 1024)
STRATEGY_VERSION = "size-6.5m-duration-12m-overlap-30s-v2"


@dataclass(frozen=True)
class ChunkPolicy:
    max_bytes: int = MAX_CHUNK_BYTES
    overlap_ms: int = 30_000
    bitrate_kbps: int = 48
    sample_rate_hz: int = 16_000
    max_duration_ms: int = 12 * 60_000
    target_duration_ms: int | None = None
    max_resize_attempts: int = 5

    @property
    def duration_ms(self) -> int:
        size_duration_ms = int(
            self.max_bytes * 8 / (self.bitrate_kbps * 1_000) * 1_000
        )
        requested_ms = (
            self.target_duration_ms
            if self.target_duration_ms is not None
            else size_duration_ms
        )
        return min(requested_ms, self.max_duration_ms)

    def validate(self) -> None:
        if self.max_bytes <= 0 or self.bitrate_kbps <= 0 or self.max_duration_ms <= 0:
            raise ValueError("chunk size and bitrate must be positive")
        if self.overlap_ms < 0 or self.duration_ms <= self.overlap_ms:
            raise ValueError("target duration must exceed overlap")


@dataclass(frozen=True)
class SizedChunk:
    recording_id: str
    chunk_id: str
    source: Path
    path: Path
    start_ms: int
    end_ms: int


def plan_sized_chunks(asset: AudioAsset, policy: ChunkPolicy) -> list[SizedChunk]:
    policy.validate()
    chunks: list[SizedChunk] = []
    start_ms = 0
    index = 1
    while start_ms < asset.duration_ms:
        end_ms = min(start_ms + policy.duration_ms, asset.duration_ms)
        chunk_id = f"{asset.id}-c{index:04d}"
        chunks.append(
            SizedChunk(
                recording_id=asset.id,
                chunk_id=chunk_id,
                source=asset.path,
                path=Path(f"{chunk_id}.mp3"),
                start_ms=start_ms,
                end_ms=end_ms,
            )
        )
        if end_ms == asset.duration_ms:
            break
        start_ms = end_ms - policy.overlap_ms
        index += 1
    return chunks


def extract_chunk_mp3(chunk: SizedChunk, output_path: Path, policy: ChunkPolicy) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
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
            f"{(chunk.end_ms - chunk.start_ms) / 1000:.3f}",
            "-i",
            str(chunk.source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(policy.sample_rate_hz),
            "-codec:a",
            "libmp3lame",
            "-b:a",
            f"{policy.bitrate_kbps}k",
            str(output_path),
        ],
        check=True,
    )


ChunkExtractor = Callable[[SizedChunk, Path, ChunkPolicy], None]


def extract_sized_chunks(
    asset: AudioAsset,
    output_dir: Path,
    policy: ChunkPolicy | None = None,
    *,
    extractor: ChunkExtractor = extract_chunk_mp3,
) -> list[SizedChunk]:
    active_policy = policy or ChunkPolicy()
    active_policy.validate()
    results: list[SizedChunk] = []
    start_ms = 0
    index = 1
    while start_ms < asset.duration_ms:
        end_ms = min(start_ms + active_policy.duration_ms, asset.duration_ms)
        chunk_id = f"{asset.id}-c{index:04d}"
        output_path = output_dir / f"{chunk_id}.mp3"
        for attempt in range(active_policy.max_resize_attempts):
            chunk = SizedChunk(
                recording_id=asset.id,
                chunk_id=chunk_id,
                source=asset.path,
                path=output_path,
                start_ms=start_ms,
                end_ms=end_ms,
            )
            extractor(chunk, output_path, active_policy)
            actual_bytes = output_path.stat().st_size
            if actual_bytes <= active_policy.max_bytes:
                results.append(chunk)
                break
            if attempt + 1 == active_policy.max_resize_attempts:
                raise ValueError(f"cannot fit {chunk_id} below chunk size limit")
            duration_ms = end_ms - start_ms
            resized_ms = int(
                duration_ms * active_policy.max_bytes / actual_bytes * 0.97
            )
            end_ms = start_ms + max(1_000, resized_ms)
        if end_ms >= asset.duration_ms:
            break
        if end_ms - start_ms <= active_policy.overlap_ms:
            raise ValueError(f"{chunk_id} is too short to preserve overlap")
        start_ms = end_ms - active_policy.overlap_ms
        index += 1
    return results
