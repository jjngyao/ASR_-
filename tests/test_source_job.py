from pathlib import Path

import pytest

from asr_notes.source_job import resolve_source_job, validate_source_name


def test_source_job_derives_workspace_and_output(tmp_path: Path) -> None:
    source = tmp_path / "data" / "7.11-7.12"
    source.mkdir(parents=True)

    job = resolve_source_job(source, tmp_path)

    assert job.name == "7.11-7.12"
    assert job.source_dir == source.resolve()
    assert job.workspace == job.product_dir
    assert job.output_path == tmp_path / "feishu-notes" / "7.11-7.12笔记.md"


def test_source_job_uses_next_copy_without_overwriting(tmp_path: Path) -> None:
    source = tmp_path / "data" / "7.11-7.12-副本"
    source.mkdir(parents=True)
    notes = tmp_path / "feishu-notes"
    notes.mkdir()
    (notes / "7.11-7.12-副本笔记.md").write_text("旧", encoding="utf-8")
    (notes / "7.11-7.12-副本1笔记.md").write_text("旧1", encoding="utf-8")

    job = resolve_source_job(source, tmp_path)

    assert job.output_path == notes / "7.11-7.12-副本2笔记.md"


def test_source_job_derives_classified_workspace_paths(tmp_path: Path) -> None:
    source = tmp_path / "data" / "7.11-7.12"
    source.mkdir(parents=True)

    job = resolve_source_job(source, tmp_path)

    assert job.chunk_dir == tmp_path / "workspace" / "ASR_truck" / "7.11-7.12"
    assert job.transcript_dir == tmp_path / "workspace" / "truck_docs" / "7.11-7.12"
    assert job.product_dir == tmp_path / "workspace" / "other" / "product" / "7.11-7.12"
    assert job.review_dir == tmp_path / "workspace" / "other" / "review" / "7.11-7.12"
    assert job.log_dir == tmp_path / "workspace" / "other" / "logs" / "7.11-7.12"


@pytest.mark.parametrize("relative", ["data", "data/one/nested", "outside"])
def test_source_must_be_direct_child_of_data(tmp_path: Path, relative: str) -> None:
    source = tmp_path / relative
    source.mkdir(parents=True)

    with pytest.raises(ValueError, match="data 的一级子文件夹"):
        resolve_source_job(source, tmp_path)


def test_source_name_must_be_safe_for_output(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="安全"):
        validate_source_name("unsafe. ")
