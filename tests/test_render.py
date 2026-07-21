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
    assert "证据索引" not in output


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


def test_render_places_a_focused_mermaid_diagram_after_each_knowledge_point() -> None:
    note = StructuredNote.model_validate(
        {
            "title": "课程笔记",
            "summary": [],
            "items": [],
            "review_flags": [],
            "knowledge_sections": [
                    {
                        "title": "向量空间",
                        "summary": "词语关系的表示空间。",
                        "paragraphs": ["词语会被放入高维向量空间。"],
                        "extensions": ["距离", "方向"],
                    "mermaid": "flowchart TD\n  A[向量空间] --> B[距离]\n  A --> C[方向]",
                    "evidence": [],
                },
                    {
                        "title": "模型生成流程",
                        "summary": "根据上下文逐步完成预测。",
                        "paragraphs": ["模型根据上下文逐步预测。"],
                        "extensions": ["输入", "预测"],
                    "mermaid": "sequenceDiagram\n  participant U as 输入\n  participant M as 模型\n  U->>M: 上下文",
                    "evidence": [],
                },
            ],
        }
    )

    output = render_markdown(note)

    assert "### 1. 向量空间" in output
    assert "> 📌 **简单概括**：词语关系的表示空间。" in output
    assert "词语会被放入高维向量空间。" in output
    assert "```mermaid\nflowchart TD" in output
    assert "### 2. 模型生成流程" in output
    assert "> 📌 **简单概括**：根据上下文逐步完成预测。" in output
    assert "模型根据上下文逐步预测。" in output
    assert "```mermaid\nsequenceDiagram" in output
    assert "mindmap" not in output


def test_render_sanitizes_evidence_ids_embedded_by_the_model() -> None:
    note = StructuredNote.model_validate(
        {
            "title": "课程笔记",
            "summary": ["摘要来自 r-5ac680bfa07a-c0001-s0001"],
            "items": [
                {
                    "kind": "question",
                    "text": "复核 [r-5ac680bfa07a 00:01:00]",
                    "evidence": [],
                }
            ],
            "review_flags": [
                "未可靠识别重叠文本，请人工复核 r-5ac680bfa07a-c0001 → r-5ac680bfa07a-c0002",
                "r-6b8cb9a3684c:p0005 质量不佳，需要检查",
            ],
            "knowledge_sections": [
                {
                    "title": "知识点",
                    "paragraphs": ["正文 r-5ac680bfa07a-c0001-s0001"],
                    "mermaid": "flowchart TD\n  A[开始] --> B[结束]",
                    "evidence": [],
                }
            ],
        }
    )

    output = render_markdown(note)

    assert "r-" not in output
    assert "00:01:00" not in output
    assert ":p0005" not in output
    assert "请人工复核相邻切片" in output
    assert "对应段落" in output
    assert "质量不佳" in output


def test_render_knowledge_point_with_summary_explanation_and_extension_table() -> None:
    note = StructuredNote.model_validate(
        {
            "title": "评测方法",
            "summary": [],
            "items": [],
            "review_flags": [],
            "knowledge_sections": [
                {
                    "title": "绝对评分法",
                    "summary": "按照固定标准独立评价单个结果。",
                    "paragraphs": ["评分时不与其他模型结果直接比较。", "可使用分数或二值结论。"],
                    "extensions": ["评分标准", "分值区间", "二值判断", "适用场景"],
                    "extension_table": {
                        "title": "绝对评分法拓展",
                        "headers": ["附属知识", "说明"],
                        "rows": [
                            {"cells": ["评分标准", "预先定义判断规则"], "evidence": []},
                            {"cells": ["二值判断", "使用是或否判断"], "evidence": []},
                        ],
                    },
                    "mermaid": "flowchart TD\n  A[单个结果] --> B[固定标准]",
                    "evidence": [],
                }
            ],
        }
    )

    output = render_markdown(note)

    assert "### 1. 绝对评分法" in output
    assert "> 📌 **简单概括**：按照固定标准独立评价单个结果。" in output
    assert "**概念解释**" in output
    assert "评分时不与其他模型结果直接比较。" in output
    assert "**拓展知识点**" in output
    assert "| 附属知识 | 说明 |" in output
    assert "- 评分标准" not in output
    assert output.index("**概念解释**") < output.index("**拓展知识点**") < output.index("```mermaid")
