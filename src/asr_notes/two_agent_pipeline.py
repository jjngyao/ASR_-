from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from asr_notes.agent_models import (
    BatchOutline,
    CleanerResult,
    RecordingHandoff,
    SectionDraft,
)
from asr_notes.asr_client import AsrClient, RequestBudget
from asr_notes.config import Settings
from asr_notes.course_client import CourseClient
from asr_notes.course_models import (
    ChapterDraft,
    ChapterPlan,
    CourseBlueprint,
    CourseDocument,
    ScoredReview,
)
from asr_notes.course_quality import chapter_passes, validate_blueprint, validate_chapter
from asr_notes.course_render import render_course_markdown
from asr_notes.chunk_transcripts import (
    ChunkTranscript,
    ChunkTranscriptionTask,
    transcribe_chunk_batch,
)
from asr_notes.inventory import build_inventory
from asr_notes.json_agent import JsonAgent
from asr_notes.models import StructuredNote
from asr_notes.render import render_markdown
from asr_notes.source_job import SourceJob
from asr_notes.size_chunks import ChunkPolicy, extract_sized_chunks
from asr_notes.storage import atomic_write_json, read_json
from asr_notes.transcript_merge import merge_chunk_texts

ModelT = TypeVar("ModelT", bound=BaseModel)

CLEANER_INSTRUCTIONS = """一次只处理当前这一份录音。逐段去除口头填充、无意义重复和明显 ASR 噪声，
但不得删掉实质信息、改变原意或合并段落 ID。识别主题、关键事实、决策、行动项和不确定项，
并建立可供下一智能体按主题检索的段落索引。所有结论必须引用输入中的 paragraph_id。"""

WRITER_INSTRUCTIONS = """你是汇总写作智能体。outline 阶段只根据多份交接包规划整批内容的统一主题和章节，
不得假装已看到完整转写；section 阶段只依据当前章节提供的清洗段落写作，保留证据边界，避免重复，
不得生成思维导图或表格，视觉结构由最终组装与独立审稿阶段完成。"""


class TypedAgent(Protocol):
    cache_identity: dict[str, str]

    def create(self, model_type: type[ModelT], stage: str, payload: object) -> ModelT: ...


class FinalNoteClient(Protocol):
    def create_note(self, stage: str, payload: object) -> StructuredNote: ...


class CourseGenerationClient(Protocol):
    def plan_course(self, payload: dict[str, object]) -> CourseBlueprint: ...

    def write_chapter(
        self, plan: ChapterPlan, source_payload: dict[str, object]
    ) -> ChapterDraft: ...

    def review_chapter(self, plan: ChapterPlan, draft: ChapterDraft) -> ScoredReview: ...

    def revise_chapter(
        self, plan: ChapterPlan, draft: ChapterDraft, review: ScoredReview
    ) -> ChapterDraft: ...

    def edit_course(
        self, blueprint: CourseBlueprint, chapters: list[ChapterDraft]
    ) -> CourseDocument: ...

    def review_course(self, document: CourseDocument) -> ScoredReview: ...

    def revise_course(
        self, document: CourseDocument, review: ScoredReview
    ) -> CourseDocument: ...


class PipelineFailed(RuntimeError):
    pass


@dataclass(frozen=True)
class PipelineClients:
    asr: Any
    cleaner: TypedAgent
    writer: TypedAgent
    note: FinalNoteClient | None = None
    course: CourseGenerationClient | None = None


@dataclass(frozen=True)
class RecordingTranscript:
    recording_id: str
    filename: str
    duration_ms: int
    text: str
    review_flags: list[str] = field(default_factory=list)


def _input_hash(stage: str, payload: object, identity: dict[str, str]) -> str:
    encoded = json.dumps(
        {"stage": stage, "payload": payload, "agent": identity},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _cached_agent_result(
    path: Path,
    model_type: type[ModelT],
    stage: str,
    payload: object,
    agent: TypedAgent,
) -> ModelT:
    digest = _input_hash(stage, payload, agent.cache_identity)
    cache_path = path.with_suffix(".cache.json")
    if path.exists() and cache_path.exists():
        cache = read_json(cache_path)
        if cache.get("input_hash") == digest:
            return model_type.model_validate(read_json(path))
    result = agent.create(model_type, stage, payload)
    atomic_write_json(path, result.model_dump(mode="json"))
    atomic_write_json(
        cache_path,
        {"input_hash": digest, "stage": stage, "agent": agent.cache_identity},
    )
    return result


def _raw_paragraphs(recording_id: str, text: str) -> list[dict[str, str]]:
    blocks = [
        value.strip()
        for value in text.replace("\r\n", "\n").split("\n\n")
        if value.strip()
    ]
    values: list[str] = []
    for block in blocks:
        sentences = re.findall(r".*?[。！？.!?]+|.+$", block, flags=re.DOTALL)
        current = ""
        for sentence in sentences:
            while len(sentence) > 4_000:
                if current:
                    values.append(current)
                    current = ""
                values.append(sentence[:4_000])
                sentence = sentence[4_000:]
            if current and len(current) + len(sentence) > 4_000:
                values.append(current)
                current = ""
            current += sentence
        if current:
            values.append(current)
    if not values:
        raise ValueError(f"empty transcript for {recording_id}")
    return [
        {"paragraph_id": f"{recording_id}:p{index:04d}", "text": value}
        for index, value in enumerate(values, start=1)
    ]


def _validate_cleaner_result(result: CleanerResult, expected_ids: set[str]) -> None:
    actual_ids = {paragraph.paragraph_id for paragraph in result.paragraphs}
    if actual_ids != expected_ids:
        raise ValueError("cleaner must preserve every paragraph_id exactly once")
    referenced = {
        paragraph_id
        for entry in result.handoff.content_index
        for paragraph_id in entry.paragraph_ids
    }
    for claim in (
        result.handoff.key_facts + result.handoff.decisions + result.handoff.actions
    ):
        referenced.update(claim.paragraph_ids)
    unknown = referenced - actual_ids
    if unknown:
        raise ValueError(f"handoff references unknown paragraph ids: {sorted(unknown)}")


def clean_recordings(
    recordings: list[RecordingTranscript],
    workspace: Path,
    agent: TypedAgent,
) -> list[CleanerResult]:
    results: list[CleanerResult] = []
    for recording in recordings:
        raw_paragraphs = _raw_paragraphs(recording.recording_id, recording.text)
        payload = {
            "recording_id": recording.recording_id,
            "filename": recording.filename,
            "duration_ms": recording.duration_ms,
            "paragraphs": raw_paragraphs,
            "requirements": {
                "preserve_all_paragraph_ids": True,
                "do_not_use_external_knowledge": True,
            },
            "source_review_flags": recording.review_flags,
        }
        result = _cached_agent_result(
            workspace / "cleaner" / f"{recording.recording_id}.json",
            CleanerResult,
            f"clean-{recording.recording_id}",
            payload,
            agent,
        )
        _validate_cleaner_result(result, {item["paragraph_id"] for item in raw_paragraphs})
        atomic_write_json(
            workspace / "handoffs" / f"{recording.recording_id}.json",
            result.handoff.model_dump(mode="json"),
        )
        results.append(result)
    return results


def paragraph_index(results: list[CleanerResult]) -> dict[str, dict[str, str]]:
    index: dict[str, dict[str, str]] = {}
    for result in results:
        for paragraph in result.paragraphs:
            if paragraph.paragraph_id in index:
                raise ValueError(f"duplicate paragraph_id: {paragraph.paragraph_id}")
            index[paragraph.paragraph_id] = paragraph.model_dump(mode="json")
    return index


def _all_handoff_ids(handoffs: list[RecordingHandoff]) -> tuple[set[str], set[str]]:
    recording_ids = {handoff.recording_id for handoff in handoffs}
    paragraph_ids = {
        paragraph_id
        for handoff in handoffs
        for entry in handoff.content_index
        for paragraph_id in entry.paragraph_ids
    }
    return recording_ids, paragraph_ids


def build_outline(
    handoffs: list[RecordingHandoff],
    workspace: Path,
    agent: TypedAgent,
) -> BatchOutline:
    payload = {"handoffs": [handoff.model_dump(mode="json") for handoff in handoffs]}
    result = _cached_agent_result(
        workspace / "writer" / "outline.json",
        BatchOutline,
        "outline",
        payload,
        agent,
    )
    recording_ids, paragraph_ids = _all_handoff_ids(handoffs)
    section_ids: set[str] = set()
    for section in result.sections:
        if section.section_id in section_ids:
            raise ValueError(f"duplicate section_id: {section.section_id}")
        section_ids.add(section.section_id)
        if not set(section.recording_ids).issubset(recording_ids):
            raise ValueError(f"outline references unknown recording: {section.section_id}")
        if not set(section.paragraph_ids).issubset(paragraph_ids):
            raise ValueError(f"outline references unknown paragraph: {section.section_id}")
    return result


def _handoffs_for_section(
    handoffs: list[RecordingHandoff], section_paragraph_ids: set[str]
) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    for handoff in handoffs:
        entries = [
            entry.model_dump(mode="json")
            for entry in handoff.content_index
            if section_paragraph_ids.intersection(entry.paragraph_ids)
        ]
        if entries:
            selected.append(
                {
                    "recording_id": handoff.recording_id,
                    "filename": handoff.filename,
                    "topic_candidates": handoff.topic_candidates,
                    "content_index": entries,
                    "review_flags": handoff.review_flags,
                }
            )
    return selected


def write_sections(
    outline: BatchOutline,
    handoffs: list[RecordingHandoff],
    paragraphs: dict[str, dict[str, str]],
    workspace: Path,
    agent: TypedAgent,
    recording_evidence: dict[str, list[dict[str, Any]]] | None = None,
) -> list[SectionDraft]:
    results: list[SectionDraft] = []
    for section in outline.sections:
        missing = set(section.paragraph_ids) - set(paragraphs)
        if missing:
            raise ValueError(f"section references missing paragraphs: {sorted(missing)}")
        section_ids = set(section.paragraph_ids)
        payload = {
            "outline": {
                "title": outline.title,
                "themes": outline.themes,
                "section_titles": [item.title for item in outline.sections],
            },
            "section": section.model_dump(mode="json"),
            "handoffs": _handoffs_for_section(handoffs, section_ids),
            "paragraphs": [paragraphs[item] for item in section.paragraph_ids],
            "evidence": [
                evidence
                for recording_id in section.recording_ids
                if recording_evidence is not None and recording_id in recording_evidence
                for evidence in recording_evidence[recording_id]
            ],
            "requirements": {
                "cite_only_supplied_evidence": True,
                "do_not_generate_visuals": True,
            },
        }
        result = _cached_agent_result(
            workspace / "writer" / "sections" / f"{section.section_id}.json",
            SectionDraft,
            f"section-{section.section_id}",
            payload,
            agent,
        )
        if result.section_id != section.section_id:
            raise ValueError("section draft id must match outline")
        results.append(result)
    return results


def assemble_note(
    outline: BatchOutline,
    sections: list[SectionDraft],
    evidence_segments: list[dict[str, Any]],
    client: FinalNoteClient,
) -> StructuredNote:
    payload = {
        "outline": outline.model_dump(mode="json"),
        "sections": [section.model_dump(mode="json") for section in sections],
        "segments": evidence_segments,
        "requirements": {
            "reference_format": (
                "https://my.feishu.cn/wiki/"
                "YWKZwCn5lisNigk4dr4cksu4n3c?from=from_copylink"
            ),
            "one_combined_note": True,
        },
    }
    return client.create_note("final", payload)


def _source_sections(
    payload: dict[str, object], source_section_ids: list[str]
) -> dict[str, object]:
    requested = set(source_section_ids)
    sections = payload.get("sections", [])
    if not isinstance(sections, list):
        raise ValueError("course payload sections must be a list")
    selected = [
        section
        for section in sections
        if isinstance(section, dict) and section.get("section_id") in requested
    ]
    return {"sections": selected, "requirements": payload.get("requirements", {})}


def _planning_payload(payload: dict[str, object]) -> dict[str, object]:
    sections = payload.get("sections", [])
    if not isinstance(sections, list):
        raise ValueError("course payload sections must be a list")
    compact_sections = []
    for section in sections:
        if not isinstance(section, dict):
            continue
        compact_sections.append(
            {
                key: value
                for key, value in section.items()
                if key not in {"paragraphs", "evidence", "items"}
            }
        )
    return {
        "sections": compact_sections,
        "requirements": payload.get("requirements", {}),
    }


def _review_record(review: ScoredReview) -> dict[str, object]:
    return review.model_dump(mode="json")


def _resume_enabled(job: SourceJob) -> bool:
    status_path = job.log_dir / "pipeline-status.json"
    if not status_path.exists():
        return False
    status = read_json(status_path)
    if "resume" in status:
        return bool(status["resume"])
    return status.get("status") != "complete"


def _passed_cached_chapter(
    job: SourceJob, plan: ChapterPlan
) -> ChapterDraft | None:
    chapter_path = job.product_dir / "chapters" / f"{plan.chapter_id}.json"
    review_paths = sorted(
        (job.review_dir / "chapters").glob(f"{plan.chapter_id}-review-*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not chapter_path.exists() or not review_paths:
        return None
    draft = ChapterDraft.model_validate(read_json(chapter_path))
    review = ScoredReview.model_validate(read_json(review_paths[0]))
    if validate_chapter(plan, draft) or not chapter_passes(review):
        return None
    return draft


def run_course_generation(
    payload: dict[str, object], client: CourseGenerationClient, job: SourceJob
) -> CourseDocument:
    section_values = payload.get("sections", [])
    if not isinstance(section_values, list):
        raise ValueError("course payload sections must be a list")
    source_section_ids = {
        str(section["section_id"])
        for section in section_values
        if isinstance(section, dict) and "section_id" in section
    }
    blueprint_path = job.product_dir / "planner" / "blueprint.json"
    resume = _resume_enabled(job)
    blueprint = (
        CourseBlueprint.model_validate(read_json(blueprint_path))
        if resume and blueprint_path.exists()
        else client.plan_course(_planning_payload(payload))
    )
    blueprint_errors = validate_blueprint(blueprint, source_section_ids)
    if blueprint_errors:
        raise PipelineFailed("; ".join(blueprint_errors))
    atomic_write_json(
        job.product_dir / "planner" / "blueprint.json",
        blueprint.model_dump(mode="json"),
    )

    chapters: list[ChapterDraft] = []
    for plan in blueprint.chapters:
        cached_draft = _passed_cached_chapter(job, plan) if resume else None
        if cached_draft is not None:
            chapters.append(cached_draft)
            continue
        draft = client.write_chapter(plan, _source_sections(payload, plan.source_section_ids))
        for attempt in range(3):
            structural_errors = validate_chapter(plan, draft)
            review = (
                ScoredReview(
                    score=0,
                    critical_issues=structural_errors,
                    revision_requests=[],
                )
                if structural_errors
                else client.review_chapter(plan, draft)
            )
            atomic_write_json(
                job.review_dir
                / "chapters"
                / f"{plan.chapter_id}-review-{attempt}.json",
                _review_record(review),
            )
            if not structural_errors and chapter_passes(review):
                break
            if attempt == 2:
                raise PipelineFailed(f"chapter review failed: {plan.chapter_id}")
            draft = client.revise_chapter(plan, draft, review)
        atomic_write_json(
            job.product_dir / "chapters" / f"{plan.chapter_id}.json",
            draft.model_dump(mode="json"),
        )
        chapters.append(draft)

    document = client.edit_course(blueprint, chapters)
    expected_chapters = {plan.chapter_id for plan in blueprint.chapters}
    actual_chapters = {chapter.chapter_id for chapter in document.chapters}
    if actual_chapters != expected_chapters:
        raise PipelineFailed("edited course must contain every planned chapter exactly once")
    for attempt in range(3):
        review = client.review_course(document)
        atomic_write_json(
            job.review_dir / "final" / f"course-review-{attempt}.json",
            _review_record(review),
        )
        if chapter_passes(review):
            break
        if attempt == 2:
            raise PipelineFailed("final course review failed")
        document = client.revise_course(document, review)
    atomic_write_json(
        job.product_dir / "editor" / "final.json",
        document.model_dump(mode="json"),
    )
    return document


def _default_clients(
    settings: Settings, budget: RequestBudget, review_dir: Path
) -> PipelineClients:
    cleaner = JsonAgent(
        settings.deepseek_api_key,
        settings.note_model,
        settings.note_base_url,
        role="cleaner",
        prompt_version="cleaner-handoff-v1",
        workspace=review_dir,
        budget=budget,
        instructions=CLEANER_INSTRUCTIONS,
    )
    writer = JsonAgent(
        settings.deepseek_api_key,
        settings.note_model,
        settings.note_base_url,
        role="writer",
        prompt_version="indexed-writer-v1",
        workspace=review_dir,
        budget=budget,
        instructions=WRITER_INSTRUCTIONS,
    )
    course = CourseClient(
        settings.deepseek_api_key,
        settings.note_model,
        settings.note_base_url,
        review_dir / "course",
        budget=budget,
    )
    return PipelineClients(
        asr=AsrClient(settings.mimo_api_key, settings.asr_model, settings.asr_base_url),
        cleaner=cleaner,
        writer=writer,
        course=course,
    )


def run_source_pipeline(
    job: SourceJob,
    settings: Settings,
    *,
    clients: PipelineClients | None = None,
) -> Path:
    budget = RequestBudget(settings.max_api_requests)
    active_clients = (
        clients
        if clients is not None
        else _default_clients(settings, budget, job.review_dir)
    )
    assets = build_inventory(job.source_dir)
    if not assets:
        raise ValueError(f"no supported audio files found in {job.source_dir}")
    previous_status_path = job.log_dir / "pipeline-status.json"
    previous_status = (
        read_json(previous_status_path) if previous_status_path.exists() else {}
    )
    resume_agents = previous_status.get("status") not in {None, "complete"}
    atomic_write_json(
        job.product_dir / "inventory.json",
        [asset.model_dump(mode="json") for asset in assets],
    )
    atomic_write_json(
        job.log_dir / "pipeline-status.json",
        {"batch": job.name, "stage": "chunking", "status": "running"},
    )

    transcripts_by_recording: dict[str, list[ChunkTranscript]] = {}
    evidence_segments: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    manifest: list[dict[str, Any]] = []
    transcription_tasks: list[ChunkTranscriptionTask] = []
    policy = ChunkPolicy()
    for asset in assets:
        try:
            chunks = extract_sized_chunks(asset, job.chunk_dir, policy)
        except Exception as error:
            errors.append(
                {
                    "recording_id": asset.id,
                    "filename": asset.path.name,
                    "chunk_id": "",
                    "error_type": type(error).__name__,
                    "message": str(error)[:500],
                }
            )
            continue
        for chunk in chunks:
            manifest.append(
                {
                    "recording_id": asset.id,
                    "filename": asset.path.name,
                    "chunk_id": chunk.chunk_id,
                    "start_ms": chunk.start_ms,
                    "end_ms": chunk.end_ms,
                    "path": str(chunk.path),
                    "size_bytes": chunk.path.stat().st_size,
                }
            )
            transcription_tasks.append(
                ChunkTranscriptionTask(
                    batch_name=job.name,
                    filename=asset.path.name,
                    chunk=chunk,
                )
            )
    batch_result = transcribe_chunk_batch(
        transcription_tasks,
        job.transcript_dir,
        active_clients.asr,
        budget,
        max_workers=3,
    )
    errors.extend(batch_result.errors)
    for transcript in batch_result.transcripts:
        transcripts_by_recording.setdefault(transcript.recording_id, []).append(transcript)
        evidence_segments.append(
            {
                "recording_id": transcript.recording_id,
                "chunk_id": transcript.chunk_id,
                "segment_id": f"{transcript.chunk_id}-s0001",
                "start_ms": transcript.start_ms,
                "end_ms": transcript.end_ms,
                "speaker_id": "UNKNOWN",
                "text_raw": transcript.text,
                "confidence": None,
            }
        )
    atomic_write_json(job.transcript_dir / "manifest.json", manifest)
    atomic_write_json(job.log_dir / "transcription-errors.json", errors)
    if errors:
        atomic_write_json(
            job.log_dir / "pipeline-status.json",
            {"batch": job.name, "stage": "transcription", "status": "failed"},
        )
        raise PipelineFailed(f"chunk ASR failed for {len(errors)} chunk(s)")

    asset_by_id = {asset.id: asset for asset in assets}
    recordings: list[RecordingTranscript] = []
    for recording_id in sorted(transcripts_by_recording):
        merged = merge_chunk_texts(transcripts_by_recording[recording_id])
        asset = asset_by_id[recording_id]
        recordings.append(
            RecordingTranscript(
                recording_id=recording_id,
                filename=asset.path.name,
                duration_ms=asset.duration_ms,
                text=merged.text,
                review_flags=merged.review_flags,
            )
        )
    atomic_write_json(
        job.log_dir / "pipeline-status.json",
        {
            "batch": job.name,
            "stage": "agents",
            "status": "running",
            "resume": resume_agents,
        },
    )

    cleaned = clean_recordings(recordings, job.product_dir, active_clients.cleaner)
    handoffs = [result.handoff for result in cleaned]
    paragraphs = paragraph_index(cleaned)
    outline = build_outline(handoffs, job.product_dir, active_clients.writer)
    evidence_by_recording: dict[str, list[dict[str, Any]]] = {}
    for item in evidence_segments:
        evidence_by_recording.setdefault(item["recording_id"], []).append(item)
    sections = write_sections(
        outline,
        handoffs,
        paragraphs,
        job.product_dir,
        active_clients.writer,
        evidence_by_recording,
    )
    section_drafts = {section.section_id: section for section in sections}
    course_sections = []
    for section in outline.sections:
        draft = section_drafts[section.section_id]
        course_sections.append(
            {
                **draft.model_dump(mode="json"),
                "purpose": section.purpose,
                "recording_ids": section.recording_ids,
                "paragraphs": [paragraphs[item] for item in section.paragraph_ids],
            }
        )
    final_payload: dict[str, object] = {
        "outline": outline.model_dump(mode="json"),
        "sections": course_sections,
        "requirements": {
            "reference_style": "第二周（1）笔记",
            "one_combined_note": True,
            "allow_marked_general_extensions": True,
        },
    }
    if active_clients.course is not None:
        document = run_course_generation(final_payload, active_clients.course, job)
        markdown = render_course_markdown(document)
    elif active_clients.note is not None:
        note = assemble_note(outline, sections, evidence_segments, active_clients.note)
        atomic_write_json(
            job.product_dir / "writer" / "final.json",
            note.model_dump(mode="json"),
        )
        markdown = render_markdown(note)
    else:
        raise ValueError("pipeline requires a course or legacy note client")
    job.output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = job.output_path.with_suffix(".tmp")
    temporary.write_text(markdown, encoding="utf-8")
    os.replace(temporary, job.output_path)
    atomic_write_json(
        job.log_dir / "pipeline-status.json",
        {"batch": job.name, "stage": "complete", "status": "complete"},
    )
    return job.output_path
