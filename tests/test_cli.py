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
    source = tmp_path / "data" / "batch"
    source.mkdir(parents=True)
    result = runner.invoke(app, ["run", "--source", str(source)])

    assert result.exit_code != 0
    assert "--confirm-cloud-upload" in result.output


def test_run_forwards_source_job(monkeypatch, tmp_path: Path) -> None:
    calls = []
    source = tmp_path / "data" / "batch"
    source.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MIMO_API_KEY", "mimo-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test")
    monkeypatch.setattr(
        "asr_notes.cli.run_source_pipeline",
        lambda job, settings: calls.append((job, settings)),
    )

    result = runner.invoke(
        app,
        [
            "run",
            "--source",
            str(source),
            "--confirm-cloud-upload",
        ],
    )

    assert result.exit_code == 0
    assert len(calls) == 1
    job, settings = calls[0]
    assert job.name == "batch"
    assert job.workspace == tmp_path / "workspace" / "other" / "product" / "batch"
    assert settings.workspace == job.workspace


def test_run_rejects_source_outside_data(tmp_path: Path) -> None:
    source = tmp_path / "other" / "batch"
    source.mkdir(parents=True)

    result = runner.invoke(
        app,
        ["run", "--source", str(source), "--confirm-cloud-upload"],
    )

    assert result.exit_code != 0
    assert "data" in result.output


def test_run_has_no_sample_minutes_option(tmp_path: Path) -> None:
    source = tmp_path / "data" / "batch"
    source.mkdir(parents=True)

    result = runner.invoke(
        app,
        [
            "run",
            "--source",
            str(source),
            "--sample-minutes",
            "20",
            "--confirm-cloud-upload",
        ],
    )

    assert result.exit_code != 0
    assert "sample-minutes" in result.output
