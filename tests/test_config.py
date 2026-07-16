from pathlib import Path

import pytest

from asr_notes.config import Settings


def test_settings_loads_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    settings = Settings.load(workspace=tmp_path)

    assert settings.asr_model == "gpt-4o-transcribe-diarize"
    assert settings.note_model == "gpt-5-mini"
    assert settings.max_audio_chunk_minutes == 15
    assert settings.max_api_requests == 100
    assert settings.workspace == tmp_path


def test_settings_requires_api_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(ValueError, match="OPENAI_API_KEY is required"):
        Settings.load(workspace=tmp_path, load_env=False)

