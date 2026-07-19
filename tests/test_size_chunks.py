from pathlib import Path

from asr_notes.audio import AudioAsset
from asr_notes.size_chunks import (
    ChunkPolicy,
    extract_sized_chunks,
    plan_sized_chunks,
)


def asset(duration_ms: int = 3_000_000) -> AudioAsset:
    return AudioAsset(
        id="r-1",
        path=Path("one.mp3"),
        sha256="abc",
        duration_ms=duration_ms,
    )


def test_plan_uses_thirty_second_overlap() -> None:
    policy = ChunkPolicy(
        target_duration_ms=1_000_000,
        max_duration_ms=1_000_000,
        overlap_ms=30_000,
    )

    chunks = plan_sized_chunks(asset(), policy)

    assert [(chunk.start_ms, chunk.end_ms) for chunk in chunks[:3]] == [
        (0, 1_000_000),
        (970_000, 1_970_000),
        (1_940_000, 2_940_000),
    ]
    assert [chunk.chunk_id for chunk in chunks[:3]] == [
        "r-1-c0001",
        "r-1-c0002",
        "r-1-c0003",
    ]


def test_short_recording_produces_one_nonempty_chunk() -> None:
    chunks = plan_sized_chunks(
        asset(duration_ms=20_000),
        ChunkPolicy(target_duration_ms=1_000_000),
    )

    assert [(chunk.start_ms, chunk.end_ms) for chunk in chunks] == [(0, 20_000)]


def test_extract_shortens_and_retries_oversized_chunk(tmp_path: Path) -> None:
    calls: list[tuple[int, int]] = []

    def fake_extract(chunk, output_path, policy) -> None:
        calls.append((chunk.start_ms, chunk.end_ms))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        size = policy.max_bytes + 1 if len(calls) == 1 else policy.max_bytes - 1
        output_path.write_bytes(b"x" * size)

    policy = ChunkPolicy(
        max_bytes=1_000,
        target_duration_ms=100_000,
        overlap_ms=30_000,
    )

    chunks = extract_sized_chunks(
        asset(duration_ms=100_000),
        tmp_path,
        policy,
        extractor=fake_extract,
    )

    assert len(calls) == 3
    assert calls[1][1] < calls[0][1]
    assert len(chunks) == 2
    assert all(chunk.path.stat().st_size <= policy.max_bytes for chunk in chunks)
    assert all(chunk.end_ms > chunk.start_ms for chunk in chunks)


def test_default_policy_is_six_point_five_mib_and_thirty_seconds() -> None:
    policy = ChunkPolicy()

    assert policy.max_bytes == int(6.5 * 1024 * 1024)
    assert policy.overlap_ms == 30_000
    assert policy.bitrate_kbps == 48
    assert policy.max_duration_ms == 12 * 60_000
    assert policy.duration_ms == 12 * 60_000


def test_duration_uses_smaller_of_size_and_time_limits() -> None:
    size_limited = ChunkPolicy(max_bytes=1_000, max_duration_ms=720_000)
    time_limited = ChunkPolicy(max_bytes=100_000_000, max_duration_ms=720_000)

    assert size_limited.duration_ms < 720_000
    assert time_limited.duration_ms == 720_000
