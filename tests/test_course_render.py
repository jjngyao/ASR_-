from asr_notes.course_models import (
    ChapterDraft,
    ContentBlock,
    CourseDocument,
    CoursePart,
)
from asr_notes.course_render import render_course_markdown
from asr_notes.models import NoteTable, NoteTableRow


def sample_course_document(*, include_mermaid: bool = True) -> CourseDocument:
    method_table = NoteTable(
        title="评测方法对比",
        headers=["方法", "判断方式", "适用场景"],
        rows=[NoteTableRow(cells=["绝对评分", "独立打分", "单模型"] )],
    )
    chapter = ChapterDraft(
        chapter_id="c01",
        title="绝对评分法：按照统一标准评价单个回答",
        intro="本章回答绝对评分法是什么。",
        blocks=[
            ContentBlock(kind="definition", title="什么是绝对评分法", body=["按照量表独立评分。"]),
            ContentBlock(kind="callout", title="📌 要点总结", body=["先统一量表。"]),
            ContentBlock(kind="extension", title="💡 拓展知识", body=["正式使用前可校准标注员。"]),
            ContentBlock(kind="table", title="方法对比", table=method_table),
        ],
        mermaid="flowchart TD\n A[评分标准] --> B[独立打分]" if include_mermaid else None,
        source_section_ids=["s0001"],
    )
    return CourseDocument(
        title="模型评测课程笔记",
        audience="初学者",
        parts=[CoursePart(part_id="p01", title="评测基础", goal="理解方法", chapter_ids=["c01"])],
        chapters=[chapter],
        glossary=NoteTable(
            title="重点术语速查表",
            headers=["术语", "说明"],
            rows=[NoteTableRow(cells=["GSB", "好、相同、差"] )],
        ),
        comparisons=[],
        review_checklist=["能解释绝对评分法"],
        quiz=["什么是绝对评分法？"],
        practice_actions=["设计一份评分量表"],
    )


def test_render_course_uses_parts_callouts_tables_and_selective_diagrams() -> None:
    output = render_course_markdown(sample_course_document())

    assert "## Part 1 · 评测基础" in output
    assert "### 一、绝对评分法：按照统一标准评价单个回答" in output
    assert "> 📌 **要点总结**" in output
    assert "> 💡 **拓展知识**" in output
    assert "| 方法 | 判断方式 | 适用场景 |" in output
    assert "```mermaid" in output
    assert "mindmap" not in output
    assert "r-" not in output


def test_render_course_does_not_add_diagram_to_text_only_chapter() -> None:
    output = render_course_markdown(sample_course_document(include_mermaid=False))

    assert "```mermaid" not in output
