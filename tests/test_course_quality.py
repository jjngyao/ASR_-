from asr_notes.course_models import (
    ChapterDraft,
    ChapterPlan,
    ContentBlock,
    CourseBlueprint,
    CoursePart,
    ScoredReview,
)
from asr_notes.course_quality import chapter_passes, validate_blueprint, validate_chapter


def plan() -> ChapterPlan:
    return ChapterPlan(
        chapter_id="c01",
        part_id="p01",
        title="绝对评分法：统一标准",
        learning_goal="理解评分",
        source_section_ids=["s0001"],
        required_topics=["绝对评分法"],
        suggested_blocks=["definition"],
    )


def blueprint_covering(section_ids: list[str]) -> CourseBlueprint:
    chapter = plan().model_copy(update={"source_section_ids": section_ids})
    return CourseBlueprint(
        title="课程",
        audience="初学者",
        parts=[CoursePart(part_id="p01", title="基础", goal="理解", chapter_ids=["c01"])],
        chapters=[chapter],
        glossary_terms=[],
        comparison_topics=[],
    )


def draft(mermaid: str | None = None) -> ChapterDraft:
    return ChapterDraft(
        chapter_id="c01",
        title="绝对评分法：统一标准",
        intro="导语",
        blocks=[ContentBlock(kind="definition", title="定义", body=["解释"] )],
        mermaid=mermaid,
        source_section_ids=["s0001"],
    )


def test_blueprint_must_cover_every_source_section() -> None:
    errors = validate_blueprint(blueprint_covering(["s0001"]), {"s0001", "s0002"})

    assert errors == ["course blueprint does not cover input section: s0002"]


def test_chapter_can_omit_mermaid_but_rejects_mindmap() -> None:
    assert validate_chapter(plan(), draft(mermaid=None)) == []
    assert "mindmap is forbidden" in validate_chapter(
        plan(), draft(mermaid="mindmap\n root((x))")
    )


def test_chapter_rejects_unmarked_extension() -> None:
    chapter = draft().model_copy(
        update={
            "blocks": [ContentBlock(kind="extension", title="补充", body=["外部知识"])]
        }
    )

    assert "extension block must be titled: 💡 拓展知识" in validate_chapter(plan(), chapter)


def test_chapter_accepts_descriptive_marked_extension_title() -> None:
    chapter = draft().model_copy(
        update={
            "blocks": [
                ContentBlock(
                    kind="extension",
                    title="💡 拓展知识：多模态产品案例",
                    body=["外部通用案例"],
                )
            ]
        }
    )

    assert validate_chapter(plan(), chapter) == []


def test_chapter_accepts_graph_alias_for_flowchart() -> None:
    assert validate_chapter(plan(), draft(mermaid="graph TD\n A[输入] --> B[输出]")) == []
    assert validate_chapter(plan(), draft(mermaid="graph LR\n A[输入] --> B[输出]")) == []


def test_review_fails_below_eighty_or_with_critical_issue() -> None:
    assert not chapter_passes(
        ScoredReview(score=79, critical_issues=[], revision_requests=[])
    )
    assert not chapter_passes(
        ScoredReview(score=90, critical_issues=["曲解原意"], revision_requests=[])
    )
    assert chapter_passes(ScoredReview(score=80, critical_issues=[], revision_requests=[]))
