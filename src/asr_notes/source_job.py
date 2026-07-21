from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class SourceJob:
    source_dir: Path
    name: str
    workspace: Path
    chunk_dir: Path
    transcript_dir: Path
    product_dir: Path
    review_dir: Path
    log_dir: Path
    output_path: Path


def validate_source_name(name: str) -> str:
    if name in {".", ".."} or INVALID_NAME.search(name) or name.rstrip(". ") != name:
        raise ValueError("源文件夹名不能安全用作输出文件名")
    return name


def next_note_output_path(notes_dir: Path, batch_name: str) -> Path:
    base = notes_dir / f"{batch_name}笔记.md"
    if not base.exists():
        return base
    index = 1
    while (candidate := notes_dir / f"{batch_name}{index}笔记.md").exists():
        index += 1
    return candidate


def resolve_source_job(source: Path, project_root: Path = Path(".")) -> SourceJob:
    root = project_root.resolve()
    data_root = (root / "data").resolve()
    source_dir = source.resolve()
    if not source_dir.is_dir() or source_dir.parent != data_root:
        raise ValueError("--source 必须是 data 的一级子文件夹")
    name = validate_source_name(source_dir.name)
    workspace_root = root / "workspace"
    product_dir = workspace_root / "other" / "product" / name
    return SourceJob(
        source_dir=source_dir,
        name=name,
        workspace=product_dir,
        chunk_dir=workspace_root / "ASR_truck" / name,
        transcript_dir=workspace_root / "truck_docs" / name,
        product_dir=product_dir,
        review_dir=workspace_root / "other" / "review" / name,
        log_dir=workspace_root / "other" / "logs" / name,
        output_path=next_note_output_path(root / "feishu-notes", name),
    )
