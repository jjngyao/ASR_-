from __future__ import annotations

import re

from asr_notes.course_models import (
    ChapterDraft,
    ChapterPlan,
    CourseBlueprint,
    ScoredReview,
)

EVIDENCE_INDEX = re.compile(
    r"(?:\br-[0-9a-f]{8,}\b|\bc\d{4}-s\d{4}\b|\b\d{2}:\d{2}:\d{2}\b)",
    re.IGNORECASE,
)


def validate_blueprint(
    blueprint: CourseBlueprint, source_section_ids: set[str]
) -> list[str]:
    errors: list[str] = []
    chapters = {chapter.chapter_id: chapter for chapter in blueprint.chapters}
    covered = {
        section_id
        for chapter in blueprint.chapters
        for section_id in chapter.source_section_ids
    }
    for section_id in sorted(source_section_ids - covered):
        errors.append(f"course blueprint does not cover input section: {section_id}")
    for section_id in sorted(covered - source_section_ids):
        errors.append(f"course blueprint references unknown input section: {section_id}")
    listed_chapters = {
        chapter_id for part in blueprint.parts for chapter_id in part.chapter_ids
    }
    for chapter_id in sorted(set(chapters) - listed_chapters):
        errors.append(f"course part does not list chapter: {chapter_id}")
    for chapter_id in sorted(listed_chapters - set(chapters)):
        errors.append(f"course part references unknown chapter: {chapter_id}")
    return errors


def validate_chapter(plan: ChapterPlan, draft: ChapterDraft) -> list[str]:
    errors: list[str] = []
    if draft.chapter_id != plan.chapter_id:
        errors.append("chapter id does not match plan")
    unknown_sources = set(draft.source_section_ids) - set(plan.source_section_ids)
    for section_id in sorted(unknown_sources):
        errors.append(f"chapter references unplanned source section: {section_id}")
    for block in draft.blocks:
        if block.kind == "extension" and not block.title.startswith("💡 拓展知识"):
            errors.append("extension block must be titled: 💡 拓展知识")
    if draft.mermaid:
        first_line = draft.mermaid.strip().splitlines()[0].strip()
        if first_line == "mindmap":
            errors.append("mindmap is forbidden")
        elif first_line not in {
            "flowchart TD",
            "flowchart LR",
            "graph TD",
            "graph LR",
            "sequenceDiagram",
        }:
            errors.append("unsupported mermaid diagram type")
    visible = "\n".join(
        [draft.title, draft.intro]
        + [block.title for block in draft.blocks]
        + [line for block in draft.blocks for line in block.body]
    )
    if EVIDENCE_INDEX.search(visible):
        errors.append("chapter contains visible evidence index")
    return errors


def chapter_passes(review: ScoredReview) -> bool:
    return review.score >= 80 and not review.critical_issues
