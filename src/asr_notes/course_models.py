from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from asr_notes.models import NoteTable

BlockKind = Literal[
    "definition",
    "principle",
    "steps",
    "example",
    "extension",
    "table",
    "callout",
    "summary",
    "checklist",
    "quiz",
]
VisualType = Literal["flowchart", "sequence", "relationship"]


class ContentBlock(BaseModel):
    kind: BlockKind
    title: str
    body: list[str] = Field(default_factory=list)
    table: NoteTable | None = None


class ChapterPlan(BaseModel):
    chapter_id: str
    part_id: str
    title: str
    learning_goal: str
    source_section_ids: list[str]
    required_topics: list[str]
    suggested_blocks: list[BlockKind]
    visual_type: VisualType | None = None


class CoursePart(BaseModel):
    part_id: str
    title: str
    goal: str
    chapter_ids: list[str]


class CourseBlueprint(BaseModel):
    title: str
    audience: str
    parts: list[CoursePart]
    chapters: list[ChapterPlan]
    glossary_terms: list[str]
    comparison_topics: list[str]


class ChapterDraft(BaseModel):
    chapter_id: str
    title: str
    intro: str
    blocks: list[ContentBlock]
    mermaid: str | None = None
    source_section_ids: list[str]


class CourseDocument(BaseModel):
    title: str
    audience: str
    parts: list[CoursePart]
    chapters: list[ChapterDraft]
    glossary: NoteTable
    comparisons: list[ContentBlock]
    review_checklist: list[str]
    quiz: list[str]
    practice_actions: list[str]


class ScoredReview(BaseModel):
    score: int = Field(ge=0, le=100)
    critical_issues: list[str]
    revision_requests: list[str]
