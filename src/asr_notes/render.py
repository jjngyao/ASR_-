from __future__ import annotations

from collections import defaultdict

from asr_notes.models import EvidenceRef, NoteItem, StructuredNote


def format_timestamp(milliseconds: int) -> str:
    total_seconds = milliseconds // 1000
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _escape_table(value: str | None) -> str:
    return (value or "—").replace("|", "\\|").replace("\n", " ")


def _evidence_text(evidence: list[EvidenceRef]) -> str:
    return "、".join(
        f"[{ref.recording_id} {format_timestamp(ref.start_ms)}]" for ref in evidence
    )


def _bullet(item: NoteItem) -> str:
    evidence = _evidence_text(item.evidence)
    suffix = f" — {evidence}" if evidence else ""
    return f"- {item.text}{suffix}"


def render_markdown(note: StructuredNote) -> str:
    by_kind: dict[str, list[NoteItem]] = defaultdict(list)
    for item in note.items:
        by_kind[item.kind].append(item)

    lines = [f"# {note.title}", "", "## 执行摘要", ""]
    lines.extend(f"- {summary}" for summary in note.summary)

    lines.extend(["", "## 核心主题", ""])
    themes = by_kind["fact"] + by_kind["opinion"] + by_kind["inference"]
    lines.extend(_bullet(item) for item in themes)

    lines.extend(["", "## 关键决策", ""])
    lines.extend(_bullet(item) for item in by_kind["decision"])

    lines.extend(
        [
            "",
            "## 行动项",
            "",
            "| 任务 | 负责人 | 截止时间 | 来源 |",
            "|---|---|---|---|",
        ]
    )
    for item in by_kind["action"]:
        lines.append(
            f"| {_escape_table(item.text)} | {_escape_table(item.owner)} | "
            f"{_escape_table(item.due_date)} | {_escape_table(_evidence_text(item.evidence))} |"
        )

    lines.extend(["", "## 分歧与未决问题", ""])
    lines.extend(_bullet(item) for item in by_kind["question"])

    lines.extend(["", "## 人物和术语复核", ""])
    lines.extend(f"- {flag}" for flag in note.review_flags)

    evidence = {
        (ref.recording_id, ref.segment_id, ref.start_ms, ref.end_ms)
        for item in note.items
        for ref in item.evidence
    }
    lines.extend(["", "## 原始转写索引", ""])
    for recording_id, segment_id, start_ms, end_ms in sorted(evidence):
        lines.append(
            f"- [{recording_id} {format_timestamp(start_ms)}–{format_timestamp(end_ms)}] "
            f"`{segment_id}`"
        )
    return "\n".join(lines).rstrip() + "\n"

