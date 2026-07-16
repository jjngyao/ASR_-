from pathlib import Path

from typer.testing import CliRunner

from asr_notes.cli import app

runner = CliRunner()


def test_doctor_reports_missing_api_key(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("MIMO_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr("asr_notes.cli.load_dotenv", lambda: None)

    result = runner.invoke(app, ["doctor", "--workspace", str(tmp_path)])

    assert result.exit_code == 1
    assert "MIMO_API_KEY" in result.output
    assert "DEEPSEEK_API_KEY" in result.output


def test_doctor_reports_missing_ffmpeg(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MIMO_API_KEY", "mimo-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test")
    monkeypatch.setattr("asr_notes.cli.shutil.which", lambda name: None)

    result = runner.invoke(app, ["doctor", "--workspace", str(tmp_path)])

    assert result.exit_code == 1
    assert "ffmpeg" in result.output


def test_run_requires_cloud_upload_confirmation(tmp_path: Path) -> None:
    result = runner.invoke(app, ["run", "--workspace", str(tmp_path)])

    assert result.exit_code != 0
    assert "--confirm-cloud-upload" in result.output


def test_run_forwards_sample_limit(monkeypatch, tmp_path: Path) -> None:
    calls: list[tuple[Path, int | None]] = []
    monkeypatch.setenv("MIMO_API_KEY", "mimo-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test")
    monkeypatch.setattr(
        "asr_notes.pipeline.run_pipeline",
        lambda settings, sample_minutes=None: calls.append((settings.workspace, sample_minutes)),
    )

    result = runner.invoke(
        app,
        [
            "run",
            "--workspace",
            str(tmp_path),
            "--sample-minutes",
            "20",
            "--confirm-cloud-upload",
        ],
    )

    assert result.exit_code == 0
    assert calls == [(tmp_path, 20)]
