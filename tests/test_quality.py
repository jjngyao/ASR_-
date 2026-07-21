from asr_notes.models import (
    EvidenceRef,
    MindMapNode,
    NoteItem,
    NoteTable,
    NoteTableRow,
    StructuredNote,
)
from asr_notes.quality import validate_structured_note


def payload_with_segment() -> dict:
    return {
        "segments": [
            {
                "segment_id": "s1",
                "start_ms": 1_000,
                "end_ms": 2_000,
                "text_raw": "证据",
            }
        ]
    }


def test_final_note_requires_visuals() -> None:
    note = StructuredNote(title="标题", summary=[], items=[], review_flags=[])

    errors = validate_structured_note(note, payload_with_segment(), require_visuals=True)

    assert "final note requires at least one knowledge section" in errors
    assert "final note requires at least one table" in errors


def test_mind_map_rejects_duplicate_missing_parent_and_cycle() -> None:
    note = StructuredNote(
        title="标题",
        summary=[],
        items=[],
        review_flags=[],
        mind_map=[
            MindMapNode(id="root", label="根"),
            MindMapNode(id="root", label="重复"),
            MindMapNode(id="orphan", label="孤儿", parent_id="missing"),
            MindMapNode(id="a", label="A", parent_id="b"),
            MindMapNode(id="b", label="B", parent_id="a"),
        ],
    )

    errors = validate_structured_note(note, payload_with_segment(), require_visuals=False)

    assert "duplicate mind map node id: root" in errors
    assert "mind map parent not found: orphan -> missing" in errors
    assert "mind map contains a cycle" in errors


def test_table_rows_must_match_header_width() -> None:
    note = StructuredNote(
        title="标题",
        summary=[],
        items=[],
        review_flags=[],
        tables=[
            NoteTable(
                title="对比",
                headers=["项目", "结论"],
                rows=[NoteTableRow(cells=["只有一列"])],
            )
        ],
    )

    errors = validate_structured_note(note, payload_with_segment(), require_visuals=False)

    assert "table '对比' row 1 has 1 cells; expected 2" in errors


def test_evidence_must_exist_and_match_source_range() -> None:
    note = StructuredNote(
        title="标题",
        summary=[],
        items=[
            NoteItem(
                kind="fact",
                text="事实一",
                evidence=[
                    EvidenceRef(
                        recording_id="r1", segment_id="missing", start_ms=0, end_ms=1
                    )
                ],
            ),
            NoteItem(
                kind="decision",
                text="事实二",
                evidence=[
                    EvidenceRef(
                        recording_id="r1", segment_id="s1", start_ms=0, end_ms=2_000
                    )
                ],
            ),
        ],
        review_flags=[],
    )

    errors = validate_structured_note(note, payload_with_segment(), require_visuals=False)

    assert "unknown evidence segment_id: missing" in errors
    assert "evidence range mismatch for s1" in errors


def test_fact_decision_and_action_require_evidence() -> None:
    note = StructuredNote(
        title="标题",
        summary=[],
        items=[NoteItem(kind="fact", text="无证据事实", evidence=[])],
        review_flags=[],
    )

    errors = validate_structured_note(note, payload_with_segment(), require_visuals=False)

    assert "fact must include evidence: 无证据事实" in errors


def test_final_note_requires_focused_knowledge_sections() -> None:
    note = StructuredNote(
        title="标题",
        summary=[],
        items=[],
        review_flags=[],
        tables=[NoteTable(title="表", headers=["项"], rows=[])],
    )

    errors = validate_structured_note(note, payload_with_segment(), require_visuals=True)

    assert "final note requires at least one knowledge section" in errors


def test_knowledge_section_rejects_missing_diagram_and_mindmap() -> None:
    note = StructuredNote.model_validate(
        {
            "title": "标题",
            "summary": [],
            "items": [],
            "review_flags": [],
            "tables": [{"title": "表", "headers": ["项"], "rows": []}],
            "knowledge_sections": [
                {"title": "无图", "paragraphs": ["内容"], "mermaid": "", "evidence": []},
                {
                    "title": "旧式图",
                    "paragraphs": ["内容"],
                    "mermaid": "mindmap\n  root((旧式图))",
                    "evidence": [],
                },
            ],
        }
    )

    errors = validate_structured_note(note, payload_with_segment(), require_visuals=True)

    assert "knowledge section '无图' requires a Mermaid diagram" in errors
    assert "knowledge section '旧式图' uses forbidden mindmap syntax" in errors


def test_knowledge_section_requires_summary_and_explanation() -> None:
    note = StructuredNote.model_validate(
        {
            "title": "标题",
            "summary": [],
            "items": [],
            "review_flags": [],
            "knowledge_sections": [
                {
                    "title": "绝对评分法",
                    "summary": "",
                    "paragraphs": [],
                    "extensions": [],
                    "mermaid": "flowchart TD\n  A[输入] --> B[评分]",
                    "evidence": [],
                }
            ],
            "tables": [{"title": "表", "headers": ["项"], "rows": []}],
        }
    )

    errors = validate_structured_note(note, payload_with_segment(), require_visuals=True)

    assert "knowledge section '绝对评分法' requires a simple summary" in errors
    assert "knowledge section '绝对评分法' requires a concept explanation" in errors


def test_four_or_more_extensions_require_a_table() -> None:
    note = StructuredNote.model_validate(
        {
            "title": "标题",
            "summary": [],
            "items": [],
            "review_flags": [],
            "knowledge_sections": [
                {
                    "title": "GSB评分法",
                    "summary": "用于比较两个结果。",
                    "paragraphs": ["通过更好、相同、更差三个结果进行判断。"],
                    "extensions": ["G", "S", "B", "适用场景"],
                    "mermaid": "flowchart TD\n  A[比较] --> B[GSB]",
                    "evidence": [],
                }
            ],
            "tables": [{"title": "表", "headers": ["项"], "rows": []}],
        }
    )

    errors = validate_structured_note(note, payload_with_segment(), require_visuals=True)

    assert "knowledge section 'GSB评分法' requires an extension table for 4 or more items" in errors


def test_final_note_must_cover_every_input_section() -> None:
    payload = {
        "sections": [
            {"section_id": "s0001", "title": "评测方法论"},
            {"section_id": "s0002", "title": "多模态技术"},
        ],
        "segments": [],
    }
    note = StructuredNote.model_validate(
        {
            "title": "标题",
            "summary": [],
            "items": [],
            "review_flags": [],
            "knowledge_sections": [
                {
                    "title": "GSB评分法",
                    "summary": "比较两个结果。",
                    "paragraphs": ["按三个结果判断。"],
                    "extensions": ["更好", "相同", "更差"],
                    "mermaid": "flowchart LR\n  A[比较] --> B[GSB]",
                    "source_section_ids": ["s0001"],
                    "evidence": [],
                }
            ],
            "tables": [{"title": "表", "headers": ["项"], "rows": []}],
        }
    )

    errors = validate_structured_note(note, payload, require_visuals=True)

    assert "final note does not cover input section: s0002" in errors
