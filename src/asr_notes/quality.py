from __future__ import annotations

from typing import Any

from asr_notes.models import EvidenceRef, StructuredNote

REQUIRES_EVIDENCE = {"fact", "decision", "action"}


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
    return evidence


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
    if require_visuals and not note.mind_map:
        errors.append("final note requires a mind map")
    if require_visuals and not note.tables:
        errors.append("final note requires at least one table")

    errors.extend(_validate_mind_map(note))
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
