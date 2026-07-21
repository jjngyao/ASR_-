from __future__ import annotations

import re
from collections import defaultdict

from asr_notes.models import MindMapNode, NoteItem, NoteTable, StructuredNote


def format_timestamp(milliseconds: int) -> str:
    total_seconds = milliseconds // 1000
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _normalize_text(value: str) -> str:
    return " ".join(value.split())


def _display_text(value: str) -> str:
    value = re.sub(
        r"\s*r-[0-9a-f]{12}-c\d{4}\s*[→➜>-]+\s*r-[0-9a-f]{12}-c\d{4}",
        "相邻切片",
        value,
        flags=re.IGNORECASE,
    )
    value = re.sub(
        r"\[r-[0-9a-f]{12}(?:-c\d{4}(?:-s\d{4})?)?\s+\d{2}:\d{2}:\d{2}"
        r"(?:\s*[–—-]\s*\d{2}:\d{2}:\d{2})?\]",
        "对应片段",
        value,
        flags=re.IGNORECASE,
    )
    value = re.sub(r"r-[0-9a-f]{12}:p\d{4}", "对应段落", value, flags=re.IGNORECASE)
    value = re.sub(
        r"r-[0-9a-f]{12}-c\d{4}-s\d{4}", "对应片段", value, flags=re.IGNORECASE
    )
    value = re.sub(r"r-[0-9a-f]{12}-c\d{4}", "对应切片", value, flags=re.IGNORECASE)
    return re.sub(r"r-[0-9a-f]{12}", "对应录音", value, flags=re.IGNORECASE)


def _escape_table(value: str | None) -> str:
    return _normalize_text(_display_text(value or "—")).replace("|", "\\|")


def _bullet(item: NoteItem) -> str:
    return f"- {_display_text(item.text)}"


def _safe_node_id(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_]", "_", value).strip("_") or "node"
    return f"n_{safe}" if safe[0].isdigit() else safe


def _tree(nodes: list[MindMapNode]) -> tuple[list[MindMapNode], dict[str, list[MindMapNode]]]:
    roots = [node for node in nodes if node.parent_id is None]
    children: dict[str, list[MindMapNode]] = defaultdict(list)
    for node in nodes:
        if node.parent_id is not None:
            children[node.parent_id].append(node)
    return roots, children


def render_mind_map(nodes: list[MindMapNode]) -> str:
    roots, children = _tree(nodes)
    lines = ["```mermaid", "mindmap"]

    def visit(node: MindMapNode, depth: int) -> None:
        label = _normalize_text(_display_text(node.label)).replace('"', "'")
        lines.append(f"{'  ' * depth}{_safe_node_id(node.id)}[\"{label}\"]")
        for child in children.get(node.id, []):
            visit(child, depth + 1)

    for root in roots:
        visit(root, 1)
    lines.append("```")
    return "\n".join(lines)


def render_mind_map_fallback(nodes: list[MindMapNode]) -> str:
    roots, children = _tree(nodes)
    lines: list[str] = []

    def visit(node: MindMapNode, depth: int) -> None:
        lines.append(f"{'  ' * depth}- {_normalize_text(_display_text(node.label))}")
        for child in children.get(node.id, []):
            visit(child, depth + 1)

    for root in roots:
        visit(root, 0)
    return "\n".join(lines)


def render_table(table: NoteTable) -> str:
    lines = [
        f"### {table.title}",
        "",
        f"| {' | '.join(_escape_table(header) for header in table.headers)} |",
        f"| {' | '.join('---' for _ in table.headers)} |",
    ]
    for row in table.rows:
        lines.append(f"| {' | '.join(_escape_table(cell) for cell in row.cells)} |")
    return "\n".join(lines)


def render_knowledge_sections(note: StructuredNote) -> list[str]:
    lines = ["", "## 一、核心知识点"]
    for index, section in enumerate(note.knowledge_sections, start=1):
        lines.extend(["", f"### {index}. {_display_text(section.title)}", ""])
        lines.append(f"> 📌 **简单概括**：{_display_text(section.summary)}")
        lines.extend(["", "**概念解释**", ""])
        for paragraph in section.paragraphs:
            lines.extend([_display_text(paragraph), ""])
        lines.extend(["**拓展知识点**", ""])
        if section.extension_table is not None:
            table = section.extension_table
            lines.extend(
                [
                    f"| {' | '.join(_escape_table(header) for header in table.headers)} |",
                    f"| {' | '.join('---' for _ in table.headers)} |",
                ]
            )
            for row in table.rows:
                lines.append(f"| {' | '.join(_escape_table(cell) for cell in row.cells)} |")
        elif section.extensions:
            lines.extend(f"- {_display_text(item)}" for item in section.extensions)
        else:
            lines.append("- 本次录音未提供额外拓展内容。")
        lines.extend(["", "```mermaid", _display_text(section.mermaid.strip()), "```"])
    return lines


def render_markdown(note: StructuredNote) -> str:
    by_kind: dict[str, list[NoteItem]] = defaultdict(list)
    for item in note.items:
        by_kind[item.kind].append(item)

    title = _display_text(note.title)
    lines = [f"# {title}", "", f"> 主题：{title}"]
    if note.summary:
        lines.extend(["", "> 📌 **核心摘要**"])
        lines.extend(f"> - {_display_text(summary)}" for summary in note.summary)

    if note.knowledge_sections:
        lines.extend(render_knowledge_sections(note))
    elif note.mind_map:
        lines.extend(
            [
                "",
                "## 一、思维导图",
                "",
                "### 1. Mermaid 图",
                "",
                render_mind_map(note.mind_map),
                "",
                "### 2. 可读层级",
                "",
                render_mind_map_fallback(note.mind_map),
            ]
        )

    themes = by_kind["fact"] + by_kind["opinion"] + by_kind["inference"]
    if themes or note.tables:
        lines.extend(["", "## 二、核心主题与内容表格", ""])
        if themes:
            lines.extend(["### 1. 核心内容", ""])
            lines.extend(_bullet(item) for item in themes)
        for table in note.tables:
            lines.extend(["", render_table(table)])

    if by_kind["decision"] or by_kind["action"]:
        lines.extend(["", "## 三、关键决策与行动项", ""])
        if by_kind["decision"]:
            lines.extend(["### 1. 关键决策", ""])
            lines.extend(_bullet(item) for item in by_kind["decision"])
        if by_kind["action"]:
            lines.extend(
                [
                    "",
                    "### 2. 行动项",
                    "",
                    "| 任务 | 负责人 | 截止时间 |",
                    "|---|---|---|",
                ]
            )
            for item in by_kind["action"]:
                lines.append(
                    f"| {_escape_table(item.text)} | {_escape_table(item.owner)} | "
                    f"{_escape_table(item.due_date)} |"
                )

    if by_kind["question"]:
        lines.extend(["", "## 四、分歧与未决问题", ""])
        lines.extend(_bullet(item) for item in by_kind["question"])

    if note.review_flags:
        lines.extend(["", "## 五、审核提示", ""])
        lines.extend(["> ❗ **需复核**"])
        lines.extend(f"> - {_display_text(flag)}" for flag in note.review_flags)
    return "\n".join(lines).rstrip() + "\n"
