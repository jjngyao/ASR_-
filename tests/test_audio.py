from pathlib import Path

from asr_notes.audio import AudioAsset, AudioChunk, extract_chunk, plan_chunks


def test_plan_chunks_preserves_absolute_offsets() -> None:
    asset = AudioAsset(
        id="r0001",
        path=Path("meeting.mp3"),
        sha256="abc",
        duration_ms=2_100_000,
    )

    chunks = plan_chunks(asset, max_minutes=15)

    assert [(chunk.start_ms, chunk.end_ms) for chunk in chunks] == [
        (0, 900_000),
        (900_000, 1_800_000),
        (1_800_000, 2_100_000),
    ]
    assert [chunk.chunk_id for chunk in chunks] == [
        "r0001-c0001",
        "r0001-c0002",
        "r0001-c0003",
    ]


def test_extract_chunk_uses_duration_not_absolute_end(monkeypatch, tmp_path: Path) -> None:
    recorded: list[list[str]] = []
    chunk = AudioChunk(
        recording_id="r0001",
        chunk_id="r0001-c0002",
        source=Path("meeting.mp3"),
        start_ms=900_000,
        end_ms=1_800_000,
    )

    def fake_run(command, **kwargs):
        recorded.append(command)

    monkeypatch.setattr("asr_notes.audio.subprocess.run", fake_run)

    extract_chunk(chunk, tmp_path / "chunk.wav")

    command = recorded[0]
    assert command[command.index("-ss") + 1] == "900.000"
    assert command[command.index("-t") + 1] == "900.000"
    assert command[-1] == str(tmp_path / "chunk.wav")

