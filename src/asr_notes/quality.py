from __future__ import annotations

from typing import Any

from asr_notes.models import EvidenceRef, StructuredNote

REQUIRES_EVIDENCE = {"fact", "decision", "action"}


def _input_section_ids(payload: object) -> set[str]:
    if not isinstance(payload, dict) or not isinstance(payload.get("sections"), list):
        return set()
    return {
        str(section["section_id"])
        for section in payload["sections"]
        if isinstance(section, dict) and section.get("section_id")
    }


def _evidence_index(value: Any) -> dict[str, tuple[str | None, int, int]]:
    index: dict[str, tuple[str | None, int, int]] = {}

    def visit(item: Any) -> None:
        if isinstance(item, dict):
            if {"segment_id", "start_ms", "end_ms"}.issubset(item):
                index[str(item["segment_id"])] = (
                    str(item["recording_id"]) if item.get("recording_id") is not None else None,
                    int(item["start_ms"]),
                    int(item["end_ms"]),
                )
            for child in item.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    return index


def _all_evidence(note: StructuredNote) -> list[EvidenceRef]:
    evidence = [ref for item in note.items for ref in item.evidence]
    evidence.extend(ref for node in note.mind_map for ref in node.evidence)
    evidence.extend(ref for table in note.tables for row in table.rows for ref in row.evidence)
    evidence.extend(ref for section in note.knowledge_sections for ref in section.evidence)
    return evidence


def _validate_knowledge_sections(note: StructuredNote) -> list[str]:
    errors: list[str] = []
    allowed_starts = ("flowchart TD", "flowchart LR", "sequenceDiagram")
    for section in note.knowledge_sections:
        if not section.summary.strip():
            errors.append(f"knowledge section '{section.title}' requires a simple summary")
        if not any(paragraph.strip() for paragraph in section.paragraphs):
            errors.append(f"knowledge section '{section.title}' requires a concept explanation")
        if len(section.extensions) >= 4 and section.extension_table is None:
            errors.append(
                f"knowledge section '{section.title}' requires an extension table for 4 or more items"
            )
        mermaid = section.mermaid.strip()
        if not mermaid:
            errors.append(f"knowledge section '{section.title}' requires a Mermaid diagram")
            continue
        if "mindmap" in mermaid.lower():
            errors.append(f"knowledge section '{section.title}' uses forbidden mindmap syntax")
        elif not mermaid.startswith(allowed_starts):
            errors.append(
                f"knowledge section '{section.title}' must use flowchart TD/LR or sequenceDiagram"
            )
    return errors


def _validate_mind_map(note: StructuredNote) -> list[str]:
    errors: list[str] = []
    ids = [node.id for node in note.mind_map]
    seen: set[str] = set()
    for node_id in ids:
        if node_id in seen:
            errors.append(f"duplicate mind map node id: {node_id}")
        seen.add(node_id)

    nodes = {node.id: node for node in note.mind_map}
    for node in note.mind_map:
        if node.parent_id is not None and node.parent_id not in nodes:
            errors.append(f"mind map parent not found: {node.id} -> {node.parent_id}")

    cycle_found = False
    for node in note.mind_map:
        trail: set[str] = set()
        current = node
        while current.parent_id is not None and current.parent_id in nodes:
            if current.id in trail:
                cycle_found = True
                break
            trail.add(current.id)
            current = nodes[current.parent_id]
        if cycle_found:
            errors.append("mind map contains a cycle")
            break

    roots = [node for node in note.mind_map if node.parent_id is None]
    if note.mind_map and len(roots) != 1:
        errors.append(f"mind map must have exactly one root; found {len(roots)}")
    return errors


def validate_structured_note(
    note: StructuredNote,
    payload: object,
    *,
    require_visuals: bool,
) -> list[str]:
    errors: list[str] = []
    if require_visuals and not note.knowledge_sections:
        errors.append("final note requires at least one knowledge section")
    if require_visuals and not note.tables:
        errors.append("final note requires at least one table")

    if require_visuals:
        input_sections = _input_section_ids(payload)
        covered_sections = {
            section_id
            for section in note.knowledge_sections
            for section_id in section.source_section_ids
        }
        for section_id in sorted(input_sections - covered_sections):
            errors.append(f"final note does not cover input section: {section_id}")
        for section_id in sorted(covered_sections - input_sections):
            errors.append(f"knowledge section references unknown input section: {section_id}")

    errors.extend(_validate_mind_map(note))
    errors.extend(_validate_knowledge_sections(note))
    for table in note.tables:
        if not table.headers:
            errors.append(f"table '{table.title}' requires at least one header")
        for index, row in enumerate(table.rows, start=1):
            if len(row.cells) != len(table.headers):
                errors.append(
                    f"table '{table.title}' row {index} has {len(row.cells)} cells; "
                    f"expected {len(table.headers)}"
                )

    for item in note.items:
        if item.kind in REQUIRES_EVIDENCE and not item.evidence:
            errors.append(f"{item.kind} must include evidence: {item.text}")

    source = _evidence_index(payload)
    for ref in _all_evidence(note):
        expected = source.get(ref.segment_id)
        if expected is None:
            errors.append(f"unknown evidence segment_id: {ref.segment_id}")
            continue
        recording_id, start_ms, end_ms = expected
        if recording_id is not None and ref.recording_id != recording_id:
            errors.append(f"evidence recording mismatch for {ref.segment_id}")
        if (ref.start_ms, ref.end_ms) != (start_ms, end_ms):
            errors.append(f"evidence range mismatch for {ref.segment_id}")
    return errors
