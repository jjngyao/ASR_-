from asr_notes.models import EvidenceRef, NoteItem, StructuredNote
from asr_notes.render import format_timestamp, render_markdown


def sample_note() -> StructuredNote:
    evidence = EvidenceRef(
        recording_id="r0001",
        segment_id="r0001-c0001-s0001",
        start_ms=60_000,
        end_ms=65_000,
    )
    return StructuredNote(
        title="项目会议",
        summary=["确认上线范围"],
        items=[
            NoteItem(kind="decision", text="先发布内测版本", evidence=[evidence]),
            NoteItem(
                kind="action",
                text="整理测试名单 | 第一批",
                owner="张三",
                due_date="2026-07-20",
                evidence=[evidence],
            ),
            NoteItem(kind="question", text="是否支持移动端", evidence=[]),
        ],
        review_flags=["确认截止日期"],
    )


def test_format_timestamp_supports_hours() -> None:
    assert format_timestamp(3_723_000) == "01:02:03"


def test_render_markdown_contains_actions_and_evidence() -> None:
    output = render_markdown(sample_note())

    assert output.startswith("# 项目会议")
    assert "## 行动项" in output
    assert "整理测试名单 \\| 第一批" in output
    assert "[r0001 00:01:00]" in output
    assert "## 原始转写索引" in output

