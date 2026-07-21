import json
from pathlib import Path

import pytest

from asr_notes.agent_models import (
    BatchOutline,
    CleanerResult,
    RecordingHandoff,
    SectionDraft,
)
from asr_notes.audio import AudioAsset
from asr_notes.config import Settings
from asr_notes.course_models import (
    ChapterDraft,
    ChapterPlan,
    ContentBlock,
    CourseBlueprint,
    CourseDocument,
    CoursePart,
    ScoredReview,
)
from asr_notes.models import EvidenceRef, NoteItem
from asr_notes.models import MindMapNode, NoteTable, NoteTableRow, StructuredNote
from asr_notes.source_job import resolve_source_job
from asr_notes.size_chunks import SizedChunk
from asr_notes.two_agent_pipeline import (
    PipelineFailed,
    PipelineClients,
    RecordingTranscript,
    assemble_note,
    build_outline,
    clean_recordings,
    paragraph_index,
    run_source_pipeline,
    run_course_generation,
    write_sections,
    _raw_paragraphs,
)


class FakeCourseClient:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.review_count = 0
        self.planner_payload = None
        self.chapter_payload = None
        self.plan = ChapterPlan(
            chapter_id="c01",
            part_id="p01",
            title="绝对评分法：统一标准",
            learning_goal="理解评分",
            source_section_ids=["s0001"],
            required_topics=["绝对评分法"],
            suggested_blocks=["definition"],
        )

    def plan_course(self, payload):
        self.calls.append("plan")
        self.planner_payload = payload
        return CourseBlueprint(
            title="评测课程",
            audience="初学者",
            parts=[CoursePart(part_id="p01", title="基础", goal="理解", chapter_ids=["c01"])],
            chapters=[self.plan],
            glossary_terms=["绝对评分法"],
            comparison_topics=[],
        )

    def write_chapter(self, plan, source_payload):
        self.calls.append("write:c01")
        self.chapter_payload = source_payload
        return ChapterDraft(
            chapter_id="c01",
            title=plan.title,
            intro="导语",
            blocks=[ContentBlock(kind="definition", title="定义", body=["解释"] )],
            source_section_ids=["s0001"],
        )

    def review_chapter(self, plan, draft):
        self.calls.append("review:c01")
        self.review_count += 1
        score = 70 if self.review_count == 1 else 85
        return ScoredReview(score=score, critical_issues=[], revision_requests=["加深"] if score < 80 else [])

    def revise_chapter(self, plan, draft, review):
        self.calls.append("revise:c01")
        return draft

    def edit_course(self, blueprint, chapters):
        self.calls.append("edit")
        return CourseDocument(
            title=blueprint.title,
            audience=blueprint.audience,
            parts=blueprint.parts,
            chapters=chapters,
            glossary=NoteTable(
                title="重点术语速查表",
                headers=["术语", "说明"],
                rows=[NoteTableRow(cells=["绝对评分法", "统一量表"] )],
            ),
            comparisons=[],
            review_checklist=["能够解释绝对评分法"],
            quiz=["什么是绝对评分法？"],
            practice_actions=["设计量表"],
        )

    def review_course(self, document):
        self.calls.append("review:final")
        return ScoredReview(score=90, critical_issues=[], revision_requests=[])

    def revise_course(self, document, review):
        self.calls.append("revise:final")
        return document


def test_course_generation_revises_only_failed_chapter_and_saves_artifacts(
    tmp_path: Path,
) -> None:
    source = tmp_path / "data" / "batch"
    source.mkdir(parents=True)
    job = resolve_source_job(source, tmp_path)
    client = FakeCourseClient()
    payload = {
        "sections": [
            {
                "section_id": "s0001",
                "title": "评测方法",
                "paragraphs": [{"paragraph_id": "p1", "text": "完整清洗正文"}],
            }
        ]
    }

    document = run_course_generation(payload, client, job)

    assert document.title == "评测课程"
    assert client.calls == [
        "plan",
        "write:c01",
        "review:c01",
        "revise:c01",
        "review:c01",
        "edit",
        "review:final",
    ]
    assert (job.product_dir / "planner" / "blueprint.json").exists()
    assert (job.product_dir / "chapters" / "c01.json").exists()
    assert (job.product_dir / "editor" / "final.json").exists()
    assert (job.review_dir / "chapters" / "c01-review-0.json").exists()
    assert "完整清洗正文" not in json.dumps(client.planner_payload, ensure_ascii=False)
    assert "完整清洗正文" in json.dumps(client.chapter_payload, ensure_ascii=False)


def test_course_generation_resumes_validated_blueprint_and_passed_chapter(
    tmp_path: Path,
) -> None:
    source = tmp_path / "data" / "batch"
    source.mkdir(parents=True)
    job = resolve_source_job(source, tmp_path)
    client = FakeCourseClient()
    blueprint = client.plan_course({"sections": [{"section_id": "s0001"}]})
    client.calls.clear()
    chapter = client.write_chapter(blueprint.chapters[0], {"sections": []})
    client.calls.clear()
    job.log_dir.mkdir(parents=True, exist_ok=True)
    (job.log_dir / "pipeline-status.json").write_text(
        json.dumps({"batch": "batch", "stage": "agents", "status": "running"}),
        encoding="utf-8",
    )
    (job.product_dir / "planner").mkdir(parents=True, exist_ok=True)
    (job.product_dir / "planner" / "blueprint.json").write_text(
        blueprint.model_dump_json(), encoding="utf-8"
    )
    (job.product_dir / "chapters").mkdir(parents=True, exist_ok=True)
    (job.product_dir / "chapters" / "c01.json").write_text(
        chapter.model_dump_json(), encoding="utf-8"
    )
    (job.review_dir / "chapters").mkdir(parents=True, exist_ok=True)
    (job.review_dir / "chapters" / "c01-review-0.json").write_text(
        ScoredReview(score=85, critical_issues=[], revision_requests=[]).model_dump_json(),
        encoding="utf-8",
    )

    run_course_generation(
        {"sections": [{"section_id": "s0001", "title": "评测方法"}]},
        client,
        job,
    )

    assert client.calls == ["edit", "review:final"]


class FakeAgent:
    def __init__(self, handler) -> None:
        self.handler = handler
        self.calls: list[tuple[type, str, object]] = []
        self.cache_identity = {"role": "fake", "prompt_version": "test"}

    def create(self, model_type, stage: str, payload: object):
        self.calls.append((model_type, stage, payload))
        return self.handler(model_type, stage, payload)


def test_raw_paragraphs_split_long_asr_text_at_sentence_boundaries() -> None:
    sentence = "这是一句包含完整语义的录音转写。"
    text = sentence * 300

    paragraphs = _raw_paragraphs("r-1", text)

    assert len(paragraphs) > 1
    assert "".join(item["text"] for item in paragraphs) == text
    assert all(len(item["text"]) <= 4_000 for item in paragraphs)
    assert [item["paragraph_id"] for item in paragraphs] == [
        f"r-1:p{index:04d}" for index in range(1, len(paragraphs) + 1)
    ]


def cleaner_result(recording_id: str, filename: str, paragraph_id: str, text: str):
    return CleanerResult.model_validate(
        {
            "recording_id": recording_id,
            "filename": filename,
            "paragraphs": [{"paragraph_id": paragraph_id, "text": text}],
            "handoff": {
                "recording_id": recording_id,
                "filename": filename,
                "topic_candidates": ["主题"],
                "key_facts": [],
                "decisions": [],
                "actions": [],
                "content_index": [
                    {"topic": "主题", "summary": text, "paragraph_ids": [paragraph_id]}
                ],
                "review_flags": [],
            },
        }
    )


def handoff(recording_id: str, paragraph_id: str) -> RecordingHandoff:
    return cleaner_result(recording_id, f"{recording_id}.mp3", paragraph_id, "摘要").handoff


def test_cleaner_uses_independent_call_per_recording_and_saves_handoffs(
    tmp_path: Path,
) -> None:
    def handler(model_type, stage, payload):
        recording_id = payload["recording_id"]
        paragraph_id = payload["paragraphs"][0]["paragraph_id"]
        return cleaner_result(recording_id, payload["filename"], paragraph_id, f"清洗-{stage}")

    agent = FakeAgent(handler)
    recordings = [
        RecordingTranscript("r-1", "one.mp3", 10_000, "原文一"),
        RecordingTranscript("r-2", "two.mp3", 20_000, "原文二"),
    ]

    results = clean_recordings(recordings, tmp_path, agent)

    assert [call[1] for call in agent.calls] == ["clean-r-1", "clean-r-2"]
    assert [result.recording_id for result in results] == ["r-1", "r-2"]
    assert (tmp_path / "handoffs" / "r-1.json").exists()
    assert (tmp_path / "handoffs" / "r-2.json").exists()
    assert (tmp_path / "cleaner" / "r-1.json").exists()


def test_outline_receives_handoffs_but_not_cleaned_full_text(tmp_path: Path) -> None:
    expected = BatchOutline.model_validate(
        {
            "title": "总主题",
            "themes": ["主题"],
            "sections": [
                {
                    "section_id": "s0001",
                    "title": "章节",
                    "purpose": "说明",
                    "recording_ids": ["r-1"],
                    "paragraph_ids": ["r-1:p0001"],
                }
            ],
        }
    )
    agent = FakeAgent(lambda model_type, stage, payload: expected)

    result = build_outline([handoff("r-1", "r-1:p0001")], tmp_path, agent)

    assert result == expected
    encoded = json.dumps(agent.calls[0][2], ensure_ascii=False)
    assert "cleaned_text" not in encoded
    assert "paragraphs" not in encoded
    assert (tmp_path / "writer" / "outline.json").exists()


def test_section_writer_receives_only_requested_paragraphs(tmp_path: Path) -> None:
    outline = BatchOutline.model_validate(
        {
            "title": "总主题",
            "themes": ["主题"],
            "sections": [
                {
                    "section_id": "s0001",
                    "title": "章节",
                    "purpose": "说明",
                    "recording_ids": ["r-1"],
                    "paragraph_ids": ["r-1:p0002"],
                }
            ],
        }
    )
    expected = SectionDraft(
        section_id="s0001",
        title="章节",
        summary=["摘要"],
        items=[
            NoteItem(
                kind="fact",
                text="事实",
                evidence=[
                    EvidenceRef(
                        recording_id="r-1",
                        segment_id="r-1-whole",
                        start_ms=0,
                        end_ms=10_000,
                    )
                ],
            )
        ],
        review_flags=[],
    )
    agent = FakeAgent(lambda model_type, stage, payload: expected)
    paragraphs = {
        "r-1:p0001": {"paragraph_id": "r-1:p0001", "text": "不相关内容"},
        "r-1:p0002": {"paragraph_id": "r-1:p0002", "text": "当前章节证据"},
    }

    result = write_sections(outline, [handoff("r-1", "r-1:p0002")], paragraphs, tmp_path, agent)

    assert result == [expected]
    encoded = json.dumps(agent.calls[0][2], ensure_ascii=False)
    assert "当前章节证据" in encoded
    assert "不相关内容" not in encoded
    assert (tmp_path / "writer" / "sections" / "s0001.json").exists()


def test_paragraph_index_rejects_duplicate_ids() -> None:
    first = cleaner_result("r-1", "one.mp3", "shared", "一")
    second = cleaner_result("r-2", "two.mp3", "shared", "二")

    try:
        paragraph_index([first, second])
    except ValueError as error:
        assert "duplicate paragraph_id" in str(error)
    else:
        raise AssertionError("duplicate paragraph ids must fail")


class FakeNoteClient:
    def __init__(self, note: StructuredNote) -> None:
        self.note = note
        self.calls: list[tuple[str, object]] = []

    def create_note(self, stage: str, payload: object) -> StructuredNote:
        self.calls.append((stage, payload))
        return self.note


def final_note() -> StructuredNote:
    return StructuredNote(
        title="7.11-7.12笔记",
        summary=["汇总"],
        items=[],
        review_flags=[],
        mind_map=[MindMapNode(id="root", label="主题")],
        tables=[
            NoteTable(
                title="信息表",
                headers=["主题"],
                rows=[NoteTableRow(cells=["内容"])],
            )
        ],
    )


def test_assembly_uses_sections_instead_of_full_transcripts(tmp_path: Path) -> None:
    outline = BatchOutline.model_validate(
        {
            "title": "总主题",
            "themes": ["主题"],
            "sections": [
                {
                    "section_id": "s0001",
                    "title": "章节",
                    "purpose": "说明",
                    "recording_ids": ["r-1"],
                    "paragraph_ids": ["r-1:p0001"],
                }
            ],
        }
    )
    section = SectionDraft(
        section_id="s0001", title="章节", summary=["摘要"], items=[], review_flags=[]
    )
    client = FakeNoteClient(final_note())

    result = assemble_note(outline, [section], [], client)

    assert result == final_note()
    payload = client.calls[0][1]
    assert "sections" in payload
    assert "transcripts" not in payload


def test_source_pipeline_creates_one_note_for_multiple_recordings(
    monkeypatch, tmp_path: Path
) -> None:
    source = tmp_path / "data" / "7.11-7.12"
    source.mkdir(parents=True)
    one = source / "01.mp3"
    two = source / "02.mp3"
    one.write_bytes(b"one")
    two.write_bytes(b"two")
    assets = [
        AudioAsset(id="r-1", path=one, sha256="one", duration_ms=10_000),
        AudioAsset(id="r-2", path=two, sha256="two", duration_ms=20_000),
    ]
    monkeypatch.setattr("asr_notes.two_agent_pipeline.build_inventory", lambda _: assets)

    def fake_extract(asset, output_dir, policy):
        output_dir.mkdir(parents=True, exist_ok=True)
        midpoint = asset.duration_ms // 2 + 1_000
        ranges = [(0, midpoint), (max(0, midpoint - 1_000), asset.duration_ms)]
        chunks = []
        for index, (start_ms, end_ms) in enumerate(ranges, start=1):
            chunk_id = f"{asset.id}-c{index:04d}"
            path = output_dir / f"{chunk_id}.mp3"
            path.write_bytes(f"audio-{chunk_id}".encode())
            chunks.append(
                SizedChunk(
                    recording_id=asset.id,
                    chunk_id=chunk_id,
                    source=asset.path,
                    path=path,
                    start_ms=start_ms,
                    end_ms=end_ms,
                )
            )
        return chunks

    monkeypatch.setattr("asr_notes.two_agent_pipeline.extract_sized_chunks", fake_extract)

    class FakeAsr:
        model = "mimo-v2.5-asr"

        def transcribe(self, path: Path) -> dict:
            return {"choices": [{"message": {"content": f"独立转写内容-{path.name}"}}]}

    def cleaner_handler(model_type, stage, payload):
        pid = payload["paragraphs"][0]["paragraph_id"]
        return cleaner_result(payload["recording_id"], payload["filename"], pid, "清洗文本")

    def writer_handler(model_type, stage, payload):
        if stage == "outline":
            return BatchOutline.model_validate(
                {
                    "title": "总主题",
                    "themes": ["主题"],
                    "sections": [
                        {
                            "section_id": "s0001",
                            "title": "章节",
                            "purpose": "说明",
                            "recording_ids": ["r-1", "r-2"],
                            "paragraph_ids": ["r-1:p0001", "r-2:p0001"],
                        }
                    ],
                }
            )
        return SectionDraft(
            section_id="s0001", title="章节", summary=["摘要"], items=[], review_flags=[]
        )

    course_client = FakeCourseClient()
    job = resolve_source_job(source, tmp_path)
    settings = Settings(
        workspace=job.workspace,
        mimo_api_key="mimo-test",
        deepseek_api_key="deepseek-test",
        asr_base_url="https://api.xiaomimimo.com/v1",
        note_base_url="https://api.deepseek.com",
        asr_model="mimo-v2.5-asr",
        note_model="deepseek-v4-pro",
        max_audio_chunk_minutes=5,
        max_api_requests=20,
    )
    clients = PipelineClients(
        asr=FakeAsr(),
        cleaner=FakeAgent(cleaner_handler),
        writer=FakeAgent(writer_handler),
        course=course_client,
    )

    output = run_source_pipeline(job, settings, clients=clients)

    assert output == tmp_path / "feishu-notes" / "7.11-7.12笔记.md"
    assert output.exists()
    assert len(list(job.chunk_dir.glob("*.mp3"))) == 4
    transcript_files = [
        path for path in job.transcript_dir.glob("*.json") if path.name != "manifest.json"
    ]
    assert len(transcript_files) == 4
    assert len(list((job.product_dir / "handoffs").glob("*.json"))) == 2
    assert (job.product_dir / "writer" / "outline.json").exists()
    assert (job.product_dir / "planner" / "blueprint.json").exists()
    assert (job.product_dir / "editor" / "final.json").exists()
    assert (job.log_dir / "transcription-errors.json").exists()
    assert len(list((tmp_path / "feishu-notes").glob("*.md"))) == 1
    assert "清洗文本" in json.dumps(course_client.chapter_payload, ensure_ascii=False)


def test_chunk_failure_preserves_old_note_and_skips_agents(monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "data" / "batch"
    source.mkdir(parents=True)
    audio = source / "one.mp3"
    audio.write_bytes(b"one")
    asset = AudioAsset(id="r-1", path=audio, sha256="one", duration_ms=100_000)
    monkeypatch.setattr("asr_notes.two_agent_pipeline.build_inventory", lambda _: [asset])

    def fake_extract(asset, output_dir, policy):
        output_dir.mkdir(parents=True, exist_ok=True)
        chunks = []
        for index in (1, 2):
            chunk_id = f"r-1-c{index:04d}"
            path = output_dir / f"{chunk_id}.mp3"
            path.write_bytes(b"audio")
            chunks.append(
                SizedChunk(
                    recording_id="r-1",
                    chunk_id=chunk_id,
                    source=audio,
                    path=path,
                    start_ms=(index - 1) * 40_000,
                    end_ms=index * 50_000,
                )
            )
        return chunks

    monkeypatch.setattr("asr_notes.two_agent_pipeline.extract_sized_chunks", fake_extract)

    class FailingAsr:
        model = "mimo-v2.5-asr"

        def transcribe(self, path: Path) -> dict:
            if "c0002" in path.name:
                raise RuntimeError("provider failure")
            return {"choices": [{"message": {"content": "第一片"}}]}

    cleaner = FakeAgent(lambda *args: (_ for _ in ()).throw(AssertionError("cleaner called")))
    writer = FakeAgent(lambda *args: (_ for _ in ()).throw(AssertionError("writer called")))
    job = resolve_source_job(source, tmp_path)
    job.output_path.parent.mkdir(parents=True)
    job.output_path.write_text("旧笔记", encoding="utf-8")
    settings = Settings(
        workspace=job.product_dir,
        mimo_api_key="mimo-test",
        deepseek_api_key="deepseek-test",
        asr_base_url="https://api.xiaomimimo.com/v1",
        note_base_url="https://api.deepseek.com",
        asr_model="mimo-v2.5-asr",
        note_model="deepseek-v4-pro",
        max_audio_chunk_minutes=5,
        max_api_requests=20,
    )

    with pytest.raises(PipelineFailed, match="ASR failed"):
        run_source_pipeline(
            job,
            settings,
            clients=PipelineClients(
                asr=FailingAsr(), cleaner=cleaner, writer=writer, note=FakeNoteClient(final_note())
            ),
        )

    assert cleaner.calls == []
    assert writer.calls == []
    assert job.output_path.read_text(encoding="utf-8") == "旧笔记"
