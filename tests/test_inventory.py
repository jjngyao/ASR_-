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
    assert assets[0].id == "r0001"
    assert assets[0].path.name == "first.mp3"
    assert assets[0].duration_ms == 12_345


def test_probe_audio_converts_seconds_to_milliseconds(monkeypatch, tmp_path: Path) -> None:
    class Result:
        stdout = '{"format":{"duration":"12.3456"}}'

    monkeypatch.setattr("asr_notes.inventory.subprocess.run", lambda *args, **kwargs: Result())

    assert probe_audio(tmp_path / "meeting.mp3") == 12_346
