from __future__ import annotations

from pathlib import Path

from asr_notes.asr_client import AsrClient, BudgetExceeded, RequestBudget
from asr_notes.audio import AudioAsset, AudioChunk, extract_chunk, plan_chunks
from asr_notes.cleaning import clean_segment, load_glossary
from asr_notes.config import Settings
from asr_notes.inventory import build_inventory
from asr_notes.models import StructuredNote, TranscriptSegment
from asr_notes.note_client import NoteClient
from asr_notes.render import render_markdown
from asr_notes.storage import atomic_write_json, read_json
from asr_notes.summarize import build_final_note, build_recording_note, build_segment_notes
from asr_notes.transcribe import transcribe_chunk


def inventory_stage(workspace: Path) -> list[AudioAsset]:
    audio_dir = workspace / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    assets = build_inventory(audio_dir)
    atomic_write_json(
        workspace / "manifests" / "inventory.json",
        [asset.model_dump(mode="json") for asset in assets],
    )
    return assets


def load_inventory(workspace: Path) -> list[AudioAsset]:
    path = workspace / "manifests" / "inventory.json"
    if not path.exists():
        return inventory_stage(workspace)
    return [AudioAsset.model_validate(item) for item in read_json(path)]


def _select_sample_chunks(
    assets: list[AudioAsset], max_minutes: int, sample_minutes: int | None
) -> list[AudioChunk]:
    if sample_minutes is not None and sample_minutes <= 0:
        raise ValueError("sample_minutes must be positive")
    chunks = [chunk for asset in assets for chunk in plan_chunks(asset, max_minutes)]
    if sample_minutes is None:
        return chunks
    remaining_ms = sample_minutes * 60_000
    selected: list[AudioChunk] = []
    for chunk in chunks:
        if remaining_ms <= 0:
            break
        duration_ms = chunk.end_ms - chunk.start_ms
        if duration_ms <= remaining_ms:
            selected.append(chunk)
            remaining_ms -= duration_ms
        else:
            selected.append(
                chunk.model_copy(
                    update={
                        "chunk_id": f"{chunk.chunk_id}-sample{remaining_ms}",
                        "end_ms": chunk.start_ms + remaining_ms,
                    }
                )
            )
            remaining_ms = 0
    return selected


def _glossary(workspace: Path) -> dict[str, str]:
    path = workspace / "glossary" / "glossary.json"
    return load_glossary(path) if path.exists() else {}


def transcribe_stage(
    settings: Settings,
    assets: list[AudioAsset],
    budget: RequestBudget,
    *,
    sample_minutes: int | None = None,
) -> dict[str, list[TranscriptSegment]]:
    client = AsrClient(settings.mimo_api_key, settings.asr_model, settings.asr_base_url)
    glossary = _glossary(settings.workspace)
    by_recording: dict[str, list[TranscriptSegment]] = {}
    errors: list[dict[str, str]] = []
    for chunk in _select_sample_chunks(assets, settings.max_audio_chunk_minutes, sample_minutes):
        try:
            chunk_path = settings.workspace / "audio_chunks" / f"{chunk.chunk_id}.wav"
            if not chunk_path.exists():
                extract_chunk(chunk, chunk_path)
            segments = transcribe_chunk(
                chunk.recording_id,
                chunk.chunk_id,
                chunk_path,
                chunk.start_ms,
                chunk.end_ms - chunk.start_ms,
                settings.workspace,
                client,
                budget,
            )
            by_recording.setdefault(chunk.recording_id, []).extend(segments)
        except BudgetExceeded:
            raise
        except Exception as error:
            errors.append(
                {
                    "recording_id": chunk.recording_id,
                    "chunk_id": chunk.chunk_id,
                    "error_type": type(error).__name__,
                    "message": str(error)[:500],
                }
            )

    atomic_write_json(
        settings.workspace / "logs" / "transcription-errors.json",
        errors,
    )

    for recording_id, segments in by_recording.items():
        clean_results = [clean_segment(segment, glossary) for segment in segments]
        payload = {
            "segments": [result.segment.model_dump(mode="json") for result in clean_results],
            "review_flags": [
                {"segment_id": result.segment.segment_id, "flags": result.review_flags}
                for result in clean_results
                if result.review_flags
            ],
        }
        atomic_write_json(
            settings.workspace / "transcripts" / "clean" / f"{recording_id}.json",
            payload,
        )
        by_recording[recording_id] = [result.segment for result in clean_results]
    return by_recording


def load_clean_transcripts(workspace: Path) -> dict[str, list[TranscriptSegment]]:
    directory = workspace / "transcripts" / "clean"
    if not directory.exists():
        return {}
    return {
        path.stem: [TranscriptSegment.model_validate(item) for item in read_json(path)["segments"]]
        for path in sorted(directory.glob("*.json"))
    }


def summarize_stage(
    settings: Settings,
    transcripts: dict[str, list[TranscriptSegment]],
    budget: RequestBudget,
) -> StructuredNote:
    if not transcripts:
        raise ValueError("no clean transcripts available to summarize")
    client = NoteClient(
        settings.deepseek_api_key,
        settings.note_model,
        settings.note_base_url,
        settings.workspace,
        budget=budget,
    )
    recording_notes: list[StructuredNote] = []
    for recording_id, segments in sorted(transcripts.items()):
        segment_notes = build_segment_notes(
            segments, client, settings.workspace / "notes" / "segments"
        )
        recording_notes.append(
            build_recording_note(
                recording_id,
                segment_notes,
                client,
                settings.workspace / "notes" / "recordings" / f"{recording_id}.json",
            )
        )
    return build_final_note(
        recording_notes,
        client,
        settings.workspace / "notes" / "final" / "final.json",
    )


def render_stage(workspace: Path, note: StructuredNote | None = None) -> Path:
    if note is None:
        note = StructuredNote.model_validate(
            read_json(workspace / "notes" / "final" / "final.json")
        )
    output_path = workspace / "notes" / "final" / "feishu-notes.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_markdown(note), encoding="utf-8")
    return output_path


def run_pipeline(settings: Settings, sample_minutes: int | None = None) -> Path:
    assets = inventory_stage(settings.workspace)
    if not assets:
        raise ValueError(f"no supported audio files found in {settings.workspace / 'audio'}")
    budget = RequestBudget(settings.max_api_requests)
    transcripts = transcribe_stage(settings, assets, budget, sample_minutes=sample_minutes)
    final_note = summarize_stage(settings, transcripts, budget)
    return render_stage(settings.workspace, final_note)
