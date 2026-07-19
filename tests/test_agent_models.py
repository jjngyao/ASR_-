import pytest
from pydantic import ValidationError

from asr_notes.agent_models import BatchOutline, CleanerResult


def test_cleaner_result_requires_indexed_paragraphs() -> None:
    with pytest.raises(ValidationError):
        CleanerResult.model_validate(
            {
                "recording_id": "r-1",
                "filename": "one.mp3",
                "paragraphs": [{"paragraph_id": "r-1:p0001", "text": "内容"}],
                "handoff": {
                    "recording_id": "r-1",
                    "filename": "one.mp3",
                    "topic_candidates": ["主题"],
                    "key_facts": [],
                    "decisions": [],
                    "actions": [],
                    "content_index": [
                        {"topic": "主题", "summary": "摘要", "paragraph_ids": []}
                    ],
                    "review_flags": [],
                },
            }
        )


def test_batch_outline_has_stable_section_sources() -> None:
    outline = BatchOutline.model_validate(
        {
            "title": "总主题",
            "themes": ["主题"],
            "sections": [
                {
                    "section_id": "s0001",
                    "title": "章节",
                    "purpose": "解释章节",
                    "recording_ids": ["r-1"],
                    "paragraph_ids": ["r-1:p0001"],
                }
            ],
        }
    )

    assert outline.sections[0].section_id == "s0001"
