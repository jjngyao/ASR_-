from __future__ import annotations

import os
import shutil
from pathlib import Path

import typer
from dotenv import load_dotenv

from asr_notes.config import Settings
from asr_notes.models import StructuredNote
from asr_notes.pipeline import (
    inventory_stage,
    load_clean_transcripts,
    load_inventory,
    render_stage,
    summarize_stage,
    transcribe_stage,
)
from asr_notes.asr_client import RequestBudget
from asr_notes.storage import read_json

app = typer.Typer(no_args_is_help=True, help="将长录音转为可追溯的飞书 Markdown 笔记。")


@app.command()
def doctor(workspace: Path = typer.Option(Path("workspace"))) -> None:
    """检查密钥、音频工具和工作目录。"""
    load_dotenv()
    errors = []
    if not os.environ.get("MIMO_API_KEY", "").strip():
        errors.append("缺少 MIMO_API_KEY")
    if not os.environ.get("DEEPSEEK_API_KEY", "").strip():
        errors.append("缺少 DEEPSEEK_API_KEY")
    for executable in ("ffmpeg", "ffprobe"):
        if shutil.which(executable) is None:
            errors.append(f"找不到 {executable}")
    try:
        workspace.mkdir(parents=True, exist_ok=True)
        probe = workspace / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as error:
        errors.append(f"工作目录不可写: {error}")
    if errors:
        for error in errors:
            typer.echo(f"[失败] {error}")
        raise typer.Exit(1)
    typer.echo("环境检查通过")


@app.command("inventory")
def inventory_command(workspace: Path = typer.Option(Path("workspace"))) -> None:
    """扫描音频并生成去重清单。"""
    assets = inventory_stage(workspace)
    typer.echo(f"发现 {len(assets)} 个唯一录音")


@app.command("transcribe")
def transcribe_command(
    workspace: Path = typer.Option(Path("workspace")),
    sample_minutes: int | None = typer.Option(None),
    confirm_cloud_upload: bool = typer.Option(False, "--confirm-cloud-upload"),
) -> None:
    """上传音频并生成块级时间范围转写。"""
    if not confirm_cloud_upload:
        raise typer.BadParameter("确认录音允许上传后传入 --confirm-cloud-upload")
    settings = Settings.load(workspace)
    transcribe_stage(
        settings,
        load_inventory(workspace),
        RequestBudget(settings.max_api_requests),
        sample_minutes=sample_minutes,
    )
    typer.echo("转写和清洗完成")


@app.command("summarize")
def summarize_command(workspace: Path = typer.Option(Path("workspace"))) -> None:
    """从清洗文本生成三级结构化笔记。"""
    settings = Settings.load(workspace)
    summarize_stage(
        settings,
        load_clean_transcripts(workspace),
        RequestBudget(settings.max_api_requests),
    )
    typer.echo("分层笔记生成完成")


@app.command("render")
def render_command(workspace: Path = typer.Option(Path("workspace"))) -> None:
    """把最终结构化笔记渲染为 Markdown。"""
    note = StructuredNote.model_validate(read_json(workspace / "notes" / "final" / "final.json"))
    typer.echo(str(render_stage(workspace, note)))


@app.command("run")
def run_command(
    workspace: Path = typer.Option(Path("workspace")),
    sample_minutes: int | None = typer.Option(None),
    confirm_cloud_upload: bool = typer.Option(False, "--confirm-cloud-upload"),
) -> None:
    """执行完整可恢复流水线。"""
    if not confirm_cloud_upload:
        raise typer.BadParameter("确认录音允许上传后传入 --confirm-cloud-upload")
    settings = Settings.load(workspace)
    from asr_notes.pipeline import run_pipeline

    output = run_pipeline(settings, sample_minutes=sample_minutes)
    if output is not None:
        typer.echo(str(output))
