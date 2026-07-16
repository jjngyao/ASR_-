from pathlib import Path

from asr_notes.storage import atomic_write_json, read_json, sha256_file


def test_atomic_json_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "state.json"

    atomic_write_json(path, {"status": "完成", "count": 1})

    assert read_json(path) == {"status": "完成", "count": 1}
    assert not list(tmp_path.glob("*.tmp"))


def test_sha256_file_is_stable_and_content_sensitive(tmp_path: Path) -> None:
    first = tmp_path / "first.bin"
    second = tmp_path / "second.bin"
    first.write_bytes(b"same bytes")
    second.write_bytes(b"same bytes")

    assert sha256_file(first) == sha256_file(second)

    second.write_bytes(b"different bytes")
    assert sha256_file(first) != sha256_file(second)
