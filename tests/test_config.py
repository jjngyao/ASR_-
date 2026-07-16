from pathlib import Path

import pytest

from asr_notes.config import Settings


def test_settings_loads_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MIMO_API_KEY", "mimo-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test")

    settings = Settings.load(workspace=tmp_path, load_env=False)

    assert settings.mimo_api_key == "mimo-test"
    assert settings.deepseek_api_key == "deepseek-test"
    assert settings.asr_base_url == "https://api.xiaomimimo.com/v1"
    assert settings.note_base_url == "https://api.deepseek.com"
    assert settings.asr_model == "mimo-v2.5-asr"
    assert settings.note_model == "deepseek-v4-pro"
    assert settings.max_audio_chunk_minutes == 5
    assert settings.max_api_requests == 150
    assert settings.workspace == tmp_path


def test_default_request_budget_covers_nominal_six_hour_pipeline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MIMO_API_KEY", "mimo-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test")
    settings = Settings.load(workspace=tmp_path, load_env=False)
    asr_requests = 6 * 60 // settings.max_audio_chunk_minutes
    segment_note_requests = 6 * 60 // 10
    recording_note_requests = 3
    final_and_review_requests = 2

    assert settings.max_api_requests >= (
        asr_requests
        + segment_note_requests
        + recording_note_requests
        + final_and_review_requests
    )


def test_settings_requires_mimo_api_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("MIMO_API_KEY", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test")

    with pytest.raises(ValueError, match="MIMO_API_KEY is required"):
        Settings.load(workspace=tmp_path, load_env=False)


def test_settings_requires_deepseek_api_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MIMO_API_KEY", "mimo-test")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY is required"):
        Settings.load(workspace=tmp_path, load_env=False)
