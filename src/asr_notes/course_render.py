from __future__ import annotations

import re

from asr_notes.course_models import ContentBlock, CourseDocument
from asr_notes.models import NoteTable
from asr_notes.render import _display_text

CHINESE_NUMERALS = [
    "一",
    "二",
    "三",
    "四",
    "五",
    "六",
    "七",
    "八",
    "九",
    "十",
    "十一",
    "十二",
    "十三",
    "十四",
    "十五",
    "十六",
    "十七",
    "十八",
    "十九",
    "二十",
    "二十一",
    "二十二",
    "二十三",
    "二十四",
    "二十五",
    "二十六",
    "二十七",
    "二十八",
    "二十九",
    "三十",
]


def _escape_cell(value: str) -> str:
    return " ".join(_display_text(value).split()).replace("|", "\\|")


def _table_lines(table: NoteTable, *, include_title: bool = True) -> list[str]:
    lines: list[str] = []
    if include_title:
        lines.extend([f"### {_display_text(table.title)}", ""])
    lines.extend(
        [
            f"| {' | '.join(_escape_cell(header) for header in table.headers)} |",
            f"| {' | '.join('---' for _ in table.headers)} |",
        ]
    )
    lines.extend(
        f"| {' | '.join(_escape_cell(cell) for cell in row.cells)} |"
        for row in table.rows
    )
    return lines


def _callout_label(title: str) -> tuple[str, str]:
    match = re.match(r"^([📌💡❗✅])\s*(.*)$", title.strip())
    if match:
        return match.group(1), match.group(2)
    return "📌", title.strip()


def _render_block(block: ContentBlock) -> list[str]:
    if block.kind == "table" and block.table is not None:
        return [f"**{_display_text(block.title)}**", "", *_table_lines(block.table, include_title=False)]
    if block.kind in {"callout", "extension"}:
        emoji, label = _callout_label(block.title)
        lines = [f"> {emoji} **{_display_text(label)}**"]
        lines.extend(f"> {_display_text(item)}" for item in block.body)
        return lines
    if block.kind in {"checklist", "quiz"}:
        return [f"**{_display_text(block.title)}**", ""] + [
            f"- [ ] {_display_text(item)}" for item in block.body
        ]
    lines = [f"**{_display_text(block.title)}**", ""]
    if block.kind == "steps":
        lines.extend(f"{index}. {_display_text(item)}" for index, item in enumerate(block.body, 1))
    elif block.kind in {"example", "summary"}:
        lines.extend(f"- {_display_text(item)}" for item in block.body)
    else:
        lines.extend(_display_text(item) for item in block.body)
    return lines


def render_course_markdown(document: CourseDocument) -> str:
    lines = [
        f"# {_display_text(document.title)}",
        "",
        f"> 适用读者：{_display_text(document.audience)}",
    ]
    chapter_map = {chapter.chapter_id: chapter for chapter in document.chapters}
    chapter_number = 0
    for part_index, part in enumerate(document.parts, start=1):
        lines.extend(["", "---", "", f"## Part {part_index} · {_display_text(part.title)}", ""])
        lines.append(f"> 📌 **本部分目标**：{_display_text(part.goal)}")
        for chapter_id in part.chapter_ids:
            chapter = chapter_map[chapter_id]
            chapter_number += 1
            number = (
                CHINESE_NUMERALS[chapter_number - 1]
                if chapter_number <= len(CHINESE_NUMERALS)
                else str(chapter_number)
            )
            lines.extend(
                [
                    "",
                    f"### {number}、{_display_text(chapter.title)}",
                    "",
                    _display_text(chapter.intro),
                ]
            )
            for block in chapter.blocks:
                lines.extend(["", *_render_block(block)])
            if chapter.mermaid:
                lines.extend(["", "```mermaid", chapter.mermaid.strip(), "```"])

    if document.comparisons:
        lines.extend(["", "---", "", "## 易混概念辨析"])
        for block in document.comparisons:
            lines.extend(["", *_render_block(block)])

    lines.extend(["", "---", "", *_table_lines(document.glossary)])
    lines.extend(["", "## 复盘清单", ""])
    lines.extend(f"- [ ] {_display_text(item)}" for item in document.review_checklist)
    lines.extend(["", "## 自测题", ""])
    lines.extend(f"{index}. {_display_text(item)}" for index, item in enumerate(document.quiz, 1))
    lines.extend(["", "## 项目实践与行动建议", ""])
    lines.extend(f"- {_display_text(item)}" for item in document.practice_actions)
    return "\n".join(lines).rstrip() + "\n"
