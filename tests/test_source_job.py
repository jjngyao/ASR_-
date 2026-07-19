from pathlib import Path

import pytest

from asr_notes.source_job import resolve_source_job, validate_source_name


def test_source_job_derives_workspace_and_output(tmp_path: Path) -> None:
    source = tmp_path / "data" / "7.11-7.12"
    source.mkdir(parents=True)

    job = resolve_source_job(source, tmp_path)

    assert job.name == "7.11-7.12"
    assert job.source_dir == source.resolve()
    assert job.workspace == tmp_path / "workspace" / "7.11-7.12"
    assert job.output_path == tmp_path / "feishu-notes" / "7.11-7.12笔记.md"


@pytest.mark.parametrize("relative", ["data", "data/one/nested", "outside"])
def test_source_must_be_direct_child_of_data(tmp_path: Path, relative: str) -> None:
    source = tmp_path / relative
    source.mkdir(parents=True)

    with pytest.raises(ValueError, match="data 的一级子文件夹"):
        resolve_source_job(source, tmp_path)


def test_source_name_must_be_safe_for_output(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="安全"):
        validate_source_name("unsafe. ")
