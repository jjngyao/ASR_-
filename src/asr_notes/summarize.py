from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Protocol

from asr_notes.models import NoteItem, StructuredNote, TranscriptSegment
from asr_notes.storage import atomic_write_json, read_json

REQUIRES_EVIDENCE = {"fact", "decision", "action"}


class StructuredNoteClient(Protocol):
    @property
    def cache_identity(self) -> dict[str, str]: ...

    def create_note(self, stage: str, payload: object) -> StructuredNote: ...


def validate_evidence(items: list[NoteItem]) -> list[str]:
    return [
        f"{item.kind} must include evidence: {item.text}"
        for item in items
        if item.kind in REQUIRES_EVIDENCE and not item.evidence
    ]


def _canonical_hash(payload: object) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _cached_note(
    path: Path,
    payload: object,
    stage: str,
    client: StructuredNoteClient,
) -> StructuredNote:
    cache_identity = client.cache_identity
    digest = _canonical_hash(
        {
            "stage": stage,
            "payload": payload,
            "client_identity": cache_identity,
        }
    )
    cache_path = path.with_suffix(".cache.json")
    if path.exists() and cache_path.exists():
        cache = read_json(cache_path)
        if cache.get("input_hash") == digest:
            return StructuredNote.model_validate(read_json(path))

    note = client.create_note(stage, payload)
    errors = validate_evidence(note.items)
    if errors:
        raise ValueError("; ".join(errors))
    atomic_write_json(path, note.model_dump(mode="json"))
    atomic_write_json(
        cache_path,
        {
            "input_hash": digest,
            "stage": stage,
            "client_identity": cache_identity,
        },
    )
    return note


def _group_segments(
    segments: list[TranscriptSegment], window_ms: int
) -> list[list[TranscriptSegment]]:
    groups: dict[tuple[str, int], list[TranscriptSegment]] = defaultdict(list)
    for segment in sorted(segments, key=lambda item: (item.recording_id, item.start_ms)):
        groups[(segment.recording_id, segment.start_ms // window_ms)].append(segment)
    return [groups[key] for key in sorted(groups)]


def build_segment_notes(
    segments: list[TranscriptSegment],
    client: StructuredNoteClient,
    output_dir: Path,
    *,
    window_minutes: int = 10,
) -> list[StructuredNote]:
    if window_minutes <= 0:
        raise ValueError("window_minutes must be positive")
    notes: list[StructuredNote] = []
    counters: dict[str, int] = defaultdict(int)
    for group in _group_segments(segments, window_minutes * 60_000):
        recording_id = group[0].recording_id
        counters[recording_id] += 1
        note_id = f"{recording_id}-n{counters[recording_id]:04d}"
        payload = {
            "recording_id": recording_id,
            "note_id": note_id,
            "segments": [segment.model_dump(mode="json") for segment in group],
        }
        notes.append(_cached_note(output_dir / f"{note_id}.json", payload, "segment", client))
    return notes


def build_recording_note(
    recording_id: str,
    segment_notes: list[StructuredNote],
    client: StructuredNoteClient,
    output_path: Path,
) -> StructuredNote:
    payload = {
        "recording_id": recording_id,
        "segment_notes": [note.model_dump(mode="json") for note in segment_notes],
    }
    return _cached_note(output_path, payload, "recording", client)


def build_final_note(
    recording_notes: list[StructuredNote],
    client: StructuredNoteClient,
    output_path: Path,
) -> StructuredNote:
    payload = {"recording_notes": [note.model_dump(mode="json") for note in recording_notes]}
    return _cached_note(output_path, payload, "final", client)
