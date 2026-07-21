from pathlib import Path
from types import SimpleNamespace

import pytest

from asr_notes.asr_client import RequestBudget
from asr_notes.models import (
    EvidenceRef,
    KnowledgeSection,
    NoteItem,
    NoteTable,
    NoteTableRow,
    ReviewResult,
    StructuredNote,
)
from asr_notes.note_client import NoteClient


def source_payload() -> dict:
    return {
        "segments": [
            {
                "recording_id": "r1",
                "segment_id": "s1",
                "start_ms": 1_000,
                "end_ms": 2_000,
                "text_raw": "已经确认方案",
            }
        ]
    }


def evidence(segment_id: str = "s1", start_ms: int = 1_000) -> EvidenceRef:
    return EvidenceRef(
        recording_id="r1",
        segment_id=segment_id,
        start_ms=start_ms,
        end_ms=2_000,
    )


def segment_note(*, segment_id: str = "s1", start_ms: int = 1_000) -> StructuredNote:
    return StructuredNote(
        title="片段",
        summary=["摘要"],
        items=[
            NoteItem(
                kind="fact",
                text="方案已经确认",
                evidence=[evidence(segment_id, start_ms)],
            )
        ],
        review_flags=[],
    )


def final_note(title: str = "总笔记") -> StructuredNote:
    return StructuredNote(
        title=title,
        summary=["核心摘要"],
        items=[],
        review_flags=[],
        knowledge_sections=[
            KnowledgeSection(
                title="核心主题",
                summary="方案已经确认。",
                paragraphs=["方案已经确认。"],
                extensions=["确认范围"],
                mermaid="flowchart TD\n  A[方案] --> B[确认]",
                evidence=[evidence()],
            )
        ],
        tables=[
            NoteTable(
                title="结论表",
                headers=["主题", "结论"],
                rows=[NoteTableRow(cells=["方案", "已确认"])],
            )
        ],
    )


class FakeCompletions:
    def __init__(self, outputs: list[str]) -> None:
        self.outputs = outputs
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        content = self.outputs.pop(0)
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def make_client(tmp_path: Path, outputs: list[str], budget: RequestBudget | None = None):
    completions = FakeCompletions(outputs)
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    client = NoteClient(
        "deepseek-test",
        "deepseek-v4-pro",
        "https://api.deepseek.com",
        tmp_path,
        sdk=sdk,
        budget=budget,
    )
    return client, completions


def test_note_client_uses_deepseek_json_output(tmp_path: Path) -> None:
    client, completions = make_client(tmp_path, [segment_note().model_dump_json()])

    result = client.create_note("segment", source_payload())

    assert result.title == "片段"
    call = completions.calls[0]
    assert call["model"] == "deepseek-v4-pro"
    assert call["response_format"] == {"type": "json_object"}
    assert call["reasoning_effort"] == "high"
    assert call["extra_body"] == {"thinking": {"type": "enabled"}}
    assert "JSON" in call["messages"][0]["content"]
    assert "不得使用录音之外的外部知识" in call["messages"][0]["content"]


def test_final_prompt_requires_focused_diagrams_and_hides_evidence(tmp_path: Path) -> None:
    client, completions = make_client(
        tmp_path,
        [final_note().model_dump_json(), ReviewResult(issues=[]).model_dump_json()],
    )

    client.create_note("final", source_payload())

    prompt = completions.calls[0]["messages"][0]["content"]
    assert "禁止 mindmap" in prompt
    assert "flowchart TD" in prompt
    assert "sequenceDiagram" in prompt
    assert "最终文档不得展示录音 ID" in prompt
    assert "绝对评分法、GSB评分法、二值判断法" in prompt
    assert "分别拆成独立知识点" in prompt
    assert "summary" in prompt
    assert "extensions 达到 4 项" in prompt
    assert "每个输入 section_id" in prompt
    assert "source_section_ids" in prompt

    review_prompt = completions.calls[1]["messages"][0]["content"]
    assert "知识点粒度" in review_prompt
    assert "4 项以上拓展" in review_prompt
    assert "所有输入章节" in review_prompt


def test_invalid_note_is_repaired_at_most_twice(tmp_path: Path) -> None:
    outputs = [
        segment_note(segment_id="missing").model_dump_json(),
        segment_note(start_ms=0).model_dump_json(),
        segment_note().model_dump_json(),
    ]
    client, completions = make_client(tmp_path, outputs)

    result = client.create_note("segment", source_payload())

    assert result == segment_note()
    assert len(completions.calls) == 3
    assert "修正" in completions.calls[1]["messages"][0]["content"]
    assert len(list((tmp_path / "attempts").glob("*.json"))) == 3


def test_validation_stops_after_two_failed_repairs(tmp_path: Path) -> None:
    invalid = segment_note(segment_id="missing").model_dump_json()
    client, completions = make_client(tmp_path, [invalid, invalid, invalid, invalid])

    with pytest.raises(ValueError, match="note validation failed after 2 repairs"):
        client.create_note("segment", source_payload())

    assert len(completions.calls) == 3


def test_final_note_retries_invalid_review_repair(tmp_path: Path) -> None:
    outputs = [
        final_note().model_dump_json(),
        ReviewResult(issues=["标题需要更明确"]).model_dump_json(),
        '{"payload":{"recording_notes":[]}}',
        final_note("录音总笔记").model_dump_json(),
    ]
    client, completions = make_client(tmp_path, outputs)

    result = client.create_note("final", source_payload())

    assert result.title == "录音总笔记"
    assert len(completions.calls) == 4
    assert "审稿" in completions.calls[1]["messages"][0]["content"]
    assert "不得使用录音之外的外部知识" in completions.calls[1]["messages"][0]["content"]
    assert "每个知识点图表" in completions.calls[1]["messages"][0]["content"]
    assert "可见证据索引" in completions.calls[1]["messages"][0]["content"]
    assert len(list((tmp_path / "reviews").glob("*.json"))) == 1


def test_note_client_consumes_shared_request_budget(tmp_path: Path) -> None:
    budget = RequestBudget(limit=1)
    client, _ = make_client(tmp_path, [segment_note().model_dump_json()], budget)

    client.create_note("segment", source_payload())

    assert budget.used == 1
