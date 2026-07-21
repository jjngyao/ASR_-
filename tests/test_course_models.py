import pytest
from pydantic import ValidationError

from asr_notes.course_models import ChapterDraft, ContentBlock, ScoredReview


def test_chapter_draft_allows_selective_visuals_and_marked_extensions() -> None:
    draft = ChapterDraft(
        chapter_id="c01",
        title="绝对评分法：按照统一标准评价单个回答",
        intro="本章解释绝对评分法。",
        blocks=[
            ContentBlock(kind="definition", title="什么是绝对评分法", body=["按标准评分。"]),
            ContentBlock(kind="extension", title="💡 拓展知识", body=["评分量表需校准。"]),
        ],
        source_section_ids=["s0001"],
    )

    assert draft.mermaid is None
    assert draft.blocks[1].kind == "extension"


def test_scored_review_requires_score_between_zero_and_one_hundred() -> None:
    with pytest.raises(ValidationError):
        ScoredReview(score=101, critical_issues=[], revision_requests=[])
