import json
from pathlib import Path

from asr_notes.models import NoteItem, StructuredNote, TranscriptSegment
from asr_notes.summarize import (
    build_final_note,
    build_recording_note,
    build_segment_notes,
    validate_evidence,
)


def test_fact_without_evidence_is_rejected() -> None:
    item = NoteItem(kind="fact", text="预算已批准", evidence=[])

    assert validate_evidence([item]) == ["fact must include evidence: 预算已批准"]


class FakeNoteClient:
    def __init__(self, identity: str = "model-a") -> None:
        self.calls: list[str] = []
        self.cache_identity = {"provider": "test", "model": identity}

    def create_note(self, stage: str, payload: object) -> StructuredNote:
        self.calls.append(stage)
        fingerprint = json.dumps(payload, ensure_ascii=False, sort_keys=True)[-40:]
        return StructuredNote(
            title=f"{stage}:{fingerprint}",
            summary=[stage],
            items=[],
            review_flags=[],
        )


def make_segment(text: str) -> TranscriptSegment:
    return TranscriptSegment(
        recording_id="r0001",
        chunk_id="r0001-c0001",
        segment_id="r0001-c0001-s0001",
        start_ms=0,
        end_ms=30_000,
        speaker_id="A",
        text_raw=text,
        text_clean=text,
    )


def run_hierarchy(workspace: Path, client: FakeNoteClient, text: str) -> StructuredNote:
    segment_notes = build_segment_notes(
        [make_segment(text)], client, workspace / "notes" / "segments"
    )
    recording_note = build_recording_note(
        "r0001",
        segment_notes,
        client,
        workspace / "notes" / "recordings" / "r0001.json",
    )
    return build_final_note([recording_note], client, workspace / "notes" / "final" / "final.json")


def test_hierarchy_reuses_cache_for_identical_inputs(tmp_path: Path) -> None:
    client = FakeNoteClient()

    first = run_hierarchy(tmp_path, client, "原始文本")
    second = run_hierarchy(tmp_path, client, "原始文本")

    assert first == second
    assert client.calls == ["segment", "recording", "final"]


def test_changed_segment_invalidates_each_ancestor(tmp_path: Path) -> None:
    client = FakeNoteClient()
    run_hierarchy(tmp_path, client, "原始文本")
    client.calls.clear()

    run_hierarchy(tmp_path, client, "修订文本")

    assert client.calls == ["segment", "recording", "final"]


def test_changed_client_identity_invalidates_each_cached_note(tmp_path: Path) -> None:
    run_hierarchy(tmp_path, FakeNoteClient("model-a"), "相同文本")
    changed_client = FakeNoteClient("model-b")

    run_hierarchy(tmp_path, changed_client, "相同文本")

    assert changed_client.calls == ["segment", "recording", "final"]
