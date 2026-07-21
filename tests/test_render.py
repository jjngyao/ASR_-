from asr_notes.models import (
    EvidenceRef,
    MindMapNode,
    NoteItem,
    NoteTable,
    NoteTableRow,
    StructuredNote,
)
from asr_notes.render import (
    format_timestamp,
    render_markdown,
    render_mind_map,
    render_mind_map_fallback,
    render_table,
)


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
        mind_map=[
            MindMapNode(id="root", label="项目会议"),
            MindMapNode(id="scope", label='上线\n范围 "内测"', parent_id="root"),
            MindMapNode(id="mobile", label="移动端", parent_id="scope"),
        ],
        tables=[
            NoteTable(
                title="范围对比",
                headers=["维度", "结论"],
                rows=[NoteTableRow(cells=["发布 | 范围", "先内测"])],
            )
        ],
    )


def test_format_timestamp_supports_hours() -> None:
    assert format_timestamp(3_723_000) == "01:02:03"


def test_render_markdown_hides_all_evidence_indexes() -> None:
    output = render_markdown(sample_note())

    assert output.startswith("# 项目会议")
    assert "> 主题：项目会议" in output
    assert "> 📌 **核心摘要**" in output
    assert "## 一、思维导图" in output
    assert "## 二、核心主题与内容表格" in output
    assert "### 2. 行动项" in output
    assert "整理测试名单 \\| 第一批" in output
    assert "r0001" not in output
    assert "r0001-c0001-s0001" not in output
    assert "00:01:00" not in output
    assert "| 任务 | 负责人 | 截止时间 |" in output
    assert "| 任务 | 负责人 | 截止时间 | 来源 |" not in output
    assert "> ❗ **需复核**" in output
    assert "原始转写索引" not in output


def test_render_mind_map_includes_mermaid_and_readable_fallback() -> None:
    nodes = sample_note().mind_map

    mermaid = render_mind_map(nodes)
    fallback = render_mind_map_fallback(nodes)

    assert mermaid.startswith("```mermaid\nmindmap")
    assert "scope[\"上线 范围 '内测'\"]" in mermaid
    assert fallback == "- 项目会议\n  - 上线 范围 \"内测\"\n    - 移动端"


def test_render_table_escapes_pipes() -> None:
    output = render_table(sample_note().tables[0])

    assert "### 范围对比" in output
    assert "| 发布 \\| 范围 | 先内测 |" in output
