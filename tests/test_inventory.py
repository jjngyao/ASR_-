from pathlib import Path

from asr_notes.inventory import build_inventory, probe_audio, supported_audio_files


def test_supported_audio_files_ignores_non_audio_and_sorts(tmp_path: Path) -> None:
    (tmp_path / "z.mp3").write_bytes(b"z")
    (tmp_path / "A.M4A").write_bytes(b"a")
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")

    assert [path.name for path in supported_audio_files(tmp_path)] == ["A.M4A", "z.mp3"]


def test_build_inventory_skips_duplicate_content(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "first.mp3").write_bytes(b"same")
    (tmp_path / "second.wav").write_bytes(b"same")
    monkeypatch.setattr("asr_notes.inventory.probe_audio", lambda path: 12_345)

    assets = build_inventory(tmp_path)

    assert len(assets) == 1
    assert assets[0].id == f"r-{assets[0].sha256[:12]}"
    assert assets[0].path.name == "first.mp3"
    assert assets[0].duration_ms == 12_345


def test_probe_audio_converts_seconds_to_milliseconds(monkeypatch, tmp_path: Path) -> None:
    class Result:
        stdout = '{"format":{"duration":"12.3456"}}'

    monkeypatch.setattr("asr_notes.inventory.subprocess.run", lambda *args, **kwargs: Result())

    assert probe_audio(tmp_path / "meeting.mp3") == 12_346


def test_recording_id_is_stable_when_an_earlier_file_is_added(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "z.mp3").write_bytes(b"original")
    monkeypatch.setattr("asr_notes.inventory.probe_audio", lambda path: 1_000)
    original_id = build_inventory(tmp_path)[0].id

    (tmp_path / "a.mp3").write_bytes(b"new")
    assets = build_inventory(tmp_path)
    retained_id = next(asset.id for asset in assets if asset.path.name == "z.mp3")

    assert retained_id == original_id
