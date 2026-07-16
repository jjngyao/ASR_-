# Cloud ASR Feishu Notes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a resumable Python CLI that transcribes batches of long recordings through a cloud diarization API and produces evidence-linked Markdown notes suitable for Feishu.

**Architecture:** A manifest-driven pipeline persists every stage as JSON: inventory, audio chunks, immutable ASR responses, normalized transcript segments, segment notes, recording notes, and a final cross-recording note. Each stage uses input hashes and explicit statuses so reruns skip completed work and downstream stages can be regenerated without paying for ASR again.

**Tech Stack:** Python 3.11+, OpenAI Python SDK, Pydantic 2, Typer, python-dotenv, pytest, Ruff, external `ffmpeg`/`ffprobe` available on `PATH`.

## Global Constraints

- Default ASR model is `gpt-4o-transcribe-diarize`, but provider and model names are configuration values.
- API keys are read only from environment variables or an ignored local `.env` file.
- Raw ASR responses are immutable and must never be overwritten.
- Every final fact, decision, and action item must retain at least one recording timestamp reference.
- Stop creating new requests when the configured cost or request budget is reached.
- First end-to-end execution uses a representative 20–30 minute sample before the complete six-hour batch.
- The first release outputs Markdown and does not log into or write directly to Feishu.

## File Map

```text
pyproject.toml                         # package metadata, dependencies, CLI and test configuration
.env.example                           # required environment variables without secrets
.gitignore                             # secrets, local workspace and caches
src/asr_notes/config.py                # validated application configuration
src/asr_notes/models.py                # shared Pydantic data contracts
src/asr_notes/storage.py               # atomic JSON reads/writes and input hashes
src/asr_notes/inventory.py             # audio discovery and ffprobe metadata
src/asr_notes/audio.py                 # chunk planning and ffmpeg extraction
src/asr_notes/asr_client.py            # cloud ASR adapter
src/asr_notes/transcribe.py            # resumable ASR orchestration
src/asr_notes/cleaning.py              # glossary-based deterministic transcript cleaning
src/asr_notes/note_client.py           # structured text-model calls
src/asr_notes/summarize.py             # hierarchical segment/recording/final summaries
src/asr_notes/render.py                # Feishu-compatible Markdown rendering
src/asr_notes/cli.py                   # user commands and stage composition
tests/                                 # unit and contract tests mirroring modules
```

---

### Task 1: Project Foundation and Persistent Contracts

**Files:**
- Create: `pyproject.toml`
- Create: `.env.example`
- Create: `.gitignore`
- Create: `src/asr_notes/__init__.py`
- Create: `src/asr_notes/config.py`
- Create: `src/asr_notes/models.py`
- Create: `src/asr_notes/storage.py`
- Create: `tests/test_config.py`
- Create: `tests/test_storage.py`

**Interfaces:**
- Consumes: environment variables and local JSON paths.
- Produces: `Settings.load()`, `TranscriptSegment`, `EvidenceRef`, `atomic_write_json()`, `read_json()`, and `sha256_file()` for every later task.

- [ ] **Step 1: Write failing configuration and storage tests**

```python
# tests/test_config.py
from asr_notes.config import Settings

def test_settings_loads_defaults(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    settings = Settings.load(workspace=tmp_path)
    assert settings.asr_model == "gpt-4o-transcribe-diarize"
    assert settings.note_model == "gpt-5-mini"
    assert settings.max_audio_chunk_minutes == 15
    assert settings.workspace == tmp_path

# tests/test_storage.py
from asr_notes.storage import atomic_write_json, read_json, sha256_file

def test_atomic_json_round_trip(tmp_path):
    path = tmp_path / "state.json"
    atomic_write_json(path, {"status": "done"})
    assert read_json(path) == {"status": "done"}

def test_sha256_file_is_stable(tmp_path):
    path = tmp_path / "audio.bin"
    path.write_bytes(b"same bytes")
    assert sha256_file(path) == sha256_file(path)
```

- [ ] **Step 2: Run tests and confirm imports fail**

Run: `python -m pytest tests/test_config.py tests/test_storage.py -q`

Expected: collection fails with `ModuleNotFoundError: No module named 'asr_notes'`.

- [ ] **Step 3: Add package metadata and dependencies**

```toml
# pyproject.toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "asr-notes"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
  "openai>=1.100,<2",
  "pydantic>=2.8,<3",
  "python-dotenv>=1.0,<2",
  "typer>=0.12,<1",
]

[project.optional-dependencies]
dev = ["pytest>=8,<9", "ruff>=0.9,<1"]

[project.scripts]
asr-notes = "asr_notes.cli:app"

[tool.pytest.ini_options]
pythonpath = ["src"]

[tool.ruff]
line-length = 100
target-version = "py311"
```

```dotenv
# .env.example
OPENAI_API_KEY=
ASR_MODEL=gpt-4o-transcribe-diarize
NOTE_MODEL=gpt-5-mini
MAX_AUDIO_CHUNK_MINUTES=15
MAX_API_REQUESTS=100
```

```gitignore
.env
.venv/
__pycache__/
.pytest_cache/
.ruff_cache/
workspace/
```

- [ ] **Step 4: Implement settings, contracts, and atomic storage**

```python
# src/asr_notes/config.py
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

@dataclass(frozen=True)
class Settings:
    workspace: Path
    api_key: str
    asr_model: str
    note_model: str
    max_audio_chunk_minutes: int
    max_api_requests: int

    @classmethod
    def load(cls, workspace: Path) -> "Settings":
        load_dotenv()
        key = os.environ.get("OPENAI_API_KEY", "")
        if not key:
            raise ValueError("OPENAI_API_KEY is required")
        return cls(
            workspace=workspace,
            api_key=key,
            asr_model=os.getenv("ASR_MODEL", "gpt-4o-transcribe-diarize"),
            note_model=os.getenv("NOTE_MODEL", "gpt-5-mini"),
            max_audio_chunk_minutes=int(os.getenv("MAX_AUDIO_CHUNK_MINUTES", "15")),
            max_api_requests=int(os.getenv("MAX_API_REQUESTS", "100")),
        )
```

```python
# src/asr_notes/models.py
from typing import Literal
from pydantic import BaseModel, Field

class EvidenceRef(BaseModel):
    recording_id: str
    segment_id: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)

class TranscriptSegment(BaseModel):
    recording_id: str
    chunk_id: str
    segment_id: str
    start_ms: int
    end_ms: int
    speaker_id: str
    text_raw: str
    text_clean: str | None = None
    confidence: float | None = None

class NoteItem(BaseModel):
    kind: Literal["fact", "opinion", "decision", "action", "question", "inference"]
    text: str
    owner: str | None = None
    due_date: str | None = None
    evidence: list[EvidenceRef]

class StructuredNote(BaseModel):
    title: str
    summary: list[str]
    items: list[NoteItem]
    review_flags: list[str]
```

```python
# src/asr_notes/storage.py
import hashlib, json, os, tempfile
from pathlib import Path
from typing import Any

def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)

def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
```

- [ ] **Step 5: Run foundation checks**

Run: `python -m pytest tests/test_config.py tests/test_storage.py -q`

Expected: `3 passed`.

Run: `python -m ruff check src tests`

Expected: `All checks passed!` after correcting import formatting reported by Ruff.

- [ ] **Step 6: Commit the foundation when the directory is initialized as Git**

```powershell
git add pyproject.toml .env.example .gitignore src/asr_notes tests/test_config.py tests/test_storage.py
git commit -m "feat: add ASR notes project foundation"
```

### Task 2: Audio Inventory and Deterministic Chunking

**Files:**
- Create: `src/asr_notes/inventory.py`
- Create: `src/asr_notes/audio.py`
- Create: `tests/test_inventory.py`
- Create: `tests/test_audio.py`

**Interfaces:**
- Consumes: `Settings.workspace`, `sha256_file()`, and audio files under `workspace/audio`.
- Produces: `probe_audio(path) -> AudioAsset`, `build_inventory(audio_dir) -> list[AudioAsset]`, `plan_chunks(asset, max_minutes) -> list[AudioChunk]`, and `extract_chunk(chunk, output_path)`.

- [ ] **Step 1: Write tests for supported files, duplicate hashes, and chunk offsets**

```python
# tests/test_audio.py
from pathlib import Path
from asr_notes.audio import AudioAsset, plan_chunks

def test_plan_chunks_preserves_absolute_offsets():
    asset = AudioAsset(id="r1", path=Path("meeting.mp3"), sha256="abc", duration_ms=2_100_000)
    chunks = plan_chunks(asset, max_minutes=15)
    assert [(c.start_ms, c.end_ms) for c in chunks] == [
        (0, 900_000), (900_000, 1_800_000), (1_800_000, 2_100_000)
    ]
```

```python
# tests/test_inventory.py
from asr_notes.inventory import supported_audio_files

def test_supported_audio_files_ignores_non_audio(tmp_path):
    (tmp_path / "a.mp3").write_bytes(b"x")
    (tmp_path / "b.m4a").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("x")
    assert [p.name for p in supported_audio_files(tmp_path)] == ["a.mp3", "b.m4a"]
```

- [ ] **Step 2: Run tests and confirm missing modules**

Run: `python -m pytest tests/test_inventory.py tests/test_audio.py -q`

Expected: collection fails because `asr_notes.audio` and `asr_notes.inventory` do not exist.

- [ ] **Step 3: Implement contracts, discovery, ffprobe, and chunk planning**

```python
# src/asr_notes/audio.py
import subprocess
from pathlib import Path
from pydantic import BaseModel

class AudioAsset(BaseModel):
    id: str
    path: Path
    sha256: str
    duration_ms: int

class AudioChunk(BaseModel):
    recording_id: str
    chunk_id: str
    source: Path
    start_ms: int
    end_ms: int

def plan_chunks(asset: AudioAsset, max_minutes: int) -> list[AudioChunk]:
    size = max_minutes * 60_000
    return [AudioChunk(recording_id=asset.id, chunk_id=f"{asset.id}-c{i:04d}", source=asset.path,
        start_ms=start, end_ms=min(start + size, asset.duration_ms))
        for i, start in enumerate(range(0, asset.duration_ms, size), start=1)]

def extract_chunk(chunk: AudioChunk, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-ss", str(chunk.start_ms / 1000), "-to", str(chunk.end_ms / 1000),
        "-i", str(chunk.source), "-vn", "-ac", "1", "-ar", "16000", str(output_path)],
        check=True)
```

```python
# src/asr_notes/inventory.py
import json, subprocess
from pathlib import Path
from asr_notes.audio import AudioAsset
from asr_notes.storage import sha256_file

EXTENSIONS = {".wav", ".mp3", ".m4a", ".mp4", ".mpeg", ".mpga", ".ogg", ".webm", ".flac"}

def supported_audio_files(audio_dir: Path) -> list[Path]:
    return sorted(p for p in audio_dir.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS)

def probe_audio(path: Path) -> int:
    result = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "json", str(path)], check=True, capture_output=True, text=True)
    return round(float(json.loads(result.stdout)["format"]["duration"]) * 1000)

def build_inventory(audio_dir: Path) -> list[AudioAsset]:
    assets, seen = [], set()
    for index, path in enumerate(supported_audio_files(audio_dir), start=1):
        digest = sha256_file(path)
        if digest in seen:
            continue
        seen.add(digest)
        assets.append(AudioAsset(id=f"r{index:04d}", path=path, sha256=digest,
                                 duration_ms=probe_audio(path)))
    return assets
```

- [ ] **Step 4: Run inventory tests**

Run: `python -m pytest tests/test_inventory.py tests/test_audio.py -q`

Expected: `2 passed`.

- [ ] **Step 5: Commit audio preparation**

```powershell
git add src/asr_notes/inventory.py src/asr_notes/audio.py tests/test_inventory.py tests/test_audio.py
git commit -m "feat: inventory and chunk long recordings"
```

### Task 3: Resumable Cloud Diarization

**Files:**
- Create: `src/asr_notes/asr_client.py`
- Create: `src/asr_notes/transcribe.py`
- Create: `tests/test_asr_client.py`
- Create: `tests/test_transcribe.py`

**Interfaces:**
- Consumes: extracted WAV chunks, `Settings.asr_model`, and `Settings.max_api_requests`.
- Produces: `AsrClient.transcribe(path: Path) -> dict`, `normalize_response(recording_id: str, chunk_id: str, offset_ms: int, raw: dict) -> list[TranscriptSegment]`, and immutable `workspace/transcripts/raw/<chunk_id>.json` files.

- [ ] **Step 1: Write contract tests using a fake ASR client**

```python
# tests/test_transcribe.py
from asr_notes.transcribe import transcribe_chunk

class FakeClient:
    calls = 0
    def transcribe(self, path):
        self.calls += 1
        return {"segments": [{"start": 1.0, "end": 2.0, "speaker": "A", "text": "你好"}]}

def test_completed_raw_response_is_not_requested_twice(tmp_path):
    client = FakeClient()
    first = transcribe_chunk("r1", "r1-c1", tmp_path / "c.wav", 10_000, tmp_path, client)
    second = transcribe_chunk("r1", "r1-c1", tmp_path / "c.wav", 10_000, tmp_path, client)
    assert first == second
    assert client.calls == 1
    assert first[0].start_ms == 11_000
```

- [ ] **Step 2: Run the test and confirm the orchestration is missing**

Run: `python -m pytest tests/test_transcribe.py -q`

Expected: import fails for `asr_notes.transcribe`.

- [ ] **Step 3: Implement the SDK adapter and lossless response serialization**

```python
# src/asr_notes/asr_client.py
from pathlib import Path
from openai import OpenAI

class AsrClient:
    def __init__(self, api_key: str, model: str):
        self.client = OpenAI(api_key=api_key)
        self.model = model

    def transcribe(self, path: Path) -> dict:
        with path.open("rb") as audio:
            response = self.client.audio.transcriptions.create(
                model=self.model, file=audio, response_format="diarized_json")
        return response.model_dump(mode="json")
```

```python
# src/asr_notes/transcribe.py
from pathlib import Path
from asr_notes.models import TranscriptSegment
from asr_notes.storage import atomic_write_json, read_json

def normalize_response(recording_id: str, chunk_id: str, offset_ms: int, raw: dict):
    return [TranscriptSegment(recording_id=recording_id, chunk_id=chunk_id,
        segment_id=f"{chunk_id}-s{i:04d}", start_ms=offset_ms + round(s["start"] * 1000),
        end_ms=offset_ms + round(s["end"] * 1000), speaker_id=s.get("speaker", "UNKNOWN"),
        text_raw=s["text"], confidence=s.get("confidence"))
        for i, s in enumerate(raw.get("segments", []), start=1)]

def transcribe_chunk(recording_id, chunk_id, audio_path, offset_ms, workspace, client):
    raw_path = workspace / "transcripts" / "raw" / f"{chunk_id}.json"
    if raw_path.exists():
        raw = read_json(raw_path)
    else:
        raw = client.transcribe(audio_path)
        atomic_write_json(raw_path, raw)
    return normalize_response(recording_id, chunk_id, offset_ms, raw)
```

- [ ] **Step 4: Run tests, then add retry classification tests for 429 and 5xx**

Run: `python -m pytest tests/test_asr_client.py tests/test_transcribe.py -q`

Expected: all tests pass; retry tests assert 429/5xx retry up to three times while 401 fails immediately. Implement retries with bounded exponential delays injected as a testable `sleep` callable.

- [ ] **Step 5: Add request-budget enforcement**

Add a `RequestBudget(limit: int)` object whose `consume()` raises `BudgetExceeded` before an API call once the count equals the limit. Test with limit `1` and two unfinished chunks; expected result is one raw response and one `BudgetExceeded`.

- [ ] **Step 6: Commit cloud transcription**

```powershell
git add src/asr_notes/asr_client.py src/asr_notes/transcribe.py tests/test_asr_client.py tests/test_transcribe.py
git commit -m "feat: add resumable diarized cloud transcription"
```

### Task 4: Deterministic Cleaning and Review Flags

**Files:**
- Create: `src/asr_notes/cleaning.py`
- Create: `tests/test_cleaning.py`
- Create: `workspace/glossary/example.json`

**Interfaces:**
- Consumes: `list[TranscriptSegment]` and an exact replacement glossary.
- Produces: cleaned segments that retain `text_raw`, plus review flags for uncertain speakers, low confidence, names, dates, and numeric expressions.

- [ ] **Step 1: Write a failing non-destructive cleaning test**

```python
from asr_notes.cleaning import clean_segment
from asr_notes.models import TranscriptSegment

def test_cleaning_preserves_raw_text_and_applies_glossary():
    segment = TranscriptSegment(recording_id="r1", chunk_id="c1", segment_id="s1",
        start_ms=0, end_ms=1000, speaker_id="A", text_raw="飞输文档")
    result = clean_segment(segment, {"飞输": "飞书"})
    assert result.segment.text_raw == "飞输文档"
    assert result.segment.text_clean == "飞书文档"
    assert result.review_flags == []
```

- [ ] **Step 2: Run the failing test**

Run: `python -m pytest tests/test_cleaning.py -q`

Expected: import fails for `asr_notes.cleaning`.

- [ ] **Step 3: Implement exact replacements and explicit flags**

```python
# src/asr_notes/cleaning.py
import re
from dataclasses import dataclass
from asr_notes.models import TranscriptSegment

@dataclass
class CleanResult:
    segment: TranscriptSegment
    review_flags: list[str]

def clean_segment(segment: TranscriptSegment, glossary: dict[str, str]) -> CleanResult:
    text = segment.text_raw.strip()
    for source, target in glossary.items():
        text = text.replace(source, target)
    flags = []
    if segment.speaker_id == "UNKNOWN": flags.append("unknown_speaker")
    if segment.confidence is not None and segment.confidence < 0.75: flags.append("low_confidence")
    if re.search(r"\d", text): flags.append("verify_number_or_date")
    return CleanResult(segment=segment.model_copy(update={"text_clean": text}), review_flags=flags)
```

- [ ] **Step 4: Run tests and commit**

Run: `python -m pytest tests/test_cleaning.py -q`

Expected: all cleaning tests pass.

```powershell
git add src/asr_notes/cleaning.py tests/test_cleaning.py workspace/glossary/example.json
git commit -m "feat: add non-destructive transcript cleaning"
```

### Task 5: Hierarchical Structured Notes

**Files:**
- Create: `src/asr_notes/note_client.py`
- Create: `src/asr_notes/summarize.py`
- Create: `tests/test_note_client.py`
- Create: `tests/test_summarize.py`

**Interfaces:**
- Consumes: cleaned transcript segments and lower-level `StructuredNote` files.
- Produces: segment, recording, and final `StructuredNote` JSON files; each material item contains evidence references.

- [ ] **Step 1: Write failing evidence-validation tests**

```python
from asr_notes.summarize import validate_evidence
from asr_notes.models import NoteItem

def test_fact_without_evidence_is_rejected():
    item = NoteItem(kind="fact", text="预算已批准", evidence=[])
    errors = validate_evidence([item])
    assert errors == ["fact must include evidence: 预算已批准"]
```

- [ ] **Step 2: Run tests and confirm missing summarizer**

Run: `python -m pytest tests/test_note_client.py tests/test_summarize.py -q`

Expected: import fails for `asr_notes.summarize`.

- [ ] **Step 3: Implement the validation boundary**

```python
# src/asr_notes/summarize.py
from asr_notes.models import NoteItem

REQUIRES_EVIDENCE = {"fact", "decision", "action"}

def validate_evidence(items: list[NoteItem]) -> list[str]:
    return [f"{item.kind} must include evidence: {item.text}"
            for item in items if item.kind in REQUIRES_EVIDENCE and not item.evidence]
```

- [ ] **Step 4: Implement structured model calls**

Create `NoteClient.create_note(stage, payload) -> StructuredNote` using the official SDK structured-output parsing method supported by the installed SDK. The system prompt must state: do not invent facts, label inference explicitly, preserve supplied evidence IDs, and place uncertain data in `review_flags`. Verify the exact SDK method against installed OpenAI SDK documentation before coding; the test injects a fake client returning a valid `StructuredNote`, so no network call runs in pytest.

- [ ] **Step 5: Implement three deterministic orchestration layers**

Add the following cache helper and orchestration functions:

```python
import hashlib
import json
from pathlib import Path
from asr_notes.models import StructuredNote
from asr_notes.storage import atomic_write_json, read_json

def _canonical_hash(payload: object) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()

def _cached_note(path: Path, payload: object, stage: str, client) -> StructuredNote:
    digest = _canonical_hash(payload)
    cache_path = path.with_suffix(".cache.json")
    if path.exists() and cache_path.exists() and read_json(cache_path)["input_hash"] == digest:
        return StructuredNote.model_validate(read_json(path))
    note = client.create_note(stage, payload)
    errors = validate_evidence(note.items)
    if errors:
        raise ValueError("; ".join(errors))
    atomic_write_json(path, note.model_dump(mode="json"))
    atomic_write_json(cache_path, {"input_hash": digest})
    return note

def build_segment_notes(segments, client, output_dir: Path) -> list[StructuredNote]:
    notes = []
    for segment in segments:
        payload = segment.model_dump(mode="json")
        path = output_dir / f"{segment.segment_id}.json"
        notes.append(_cached_note(path, payload, "segment", client))
    return notes

def build_recording_note(recording_id: str, segment_notes: list[StructuredNote],
                         client, output_path: Path) -> StructuredNote:
    payload = {"recording_id": recording_id,
               "segment_notes": [note.model_dump(mode="json") for note in segment_notes]}
    return _cached_note(output_path, payload, "recording", client)

def build_final_note(recording_notes: list[StructuredNote], client,
                     output_path: Path) -> StructuredNote:
    payload = {"recording_notes": [note.model_dump(mode="json") for note in recording_notes]}
    return _cached_note(output_path, payload, "final", client)
```

Each function computes a SHA-256 hash of its canonical JSON input and stores it beside the output. If the hash matches, reuse the prior output. If it changes, regenerate only that node and its ancestors. Tests use two recordings, modify one segment, and assert only that recording summary and the final summary are called again.

- [ ] **Step 6: Run note tests and commit**

Run: `python -m pytest tests/test_note_client.py tests/test_summarize.py -q`

Expected: evidence rejection, cache reuse, and selective invalidation tests pass.

```powershell
git add src/asr_notes/note_client.py src/asr_notes/summarize.py tests/test_note_client.py tests/test_summarize.py
git commit -m "feat: generate evidence-linked hierarchical notes"
```

### Task 6: Feishu Markdown Renderer and CLI

**Files:**
- Create: `src/asr_notes/render.py`
- Create: `src/asr_notes/cli.py`
- Create: `tests/test_render.py`
- Create: `tests/test_cli.py`
- Create: `README.md`

**Interfaces:**
- Consumes: pipeline configuration, audio directory, and final `StructuredNote`.
- Produces: `workspace/notes/final/feishu-notes.md` and commands `doctor`, `inventory`, `transcribe`, `summarize`, `render`, and `run`.

- [ ] **Step 1: Write a failing Markdown rendering test**

```python
from asr_notes.render import format_timestamp, render_markdown

def test_timestamp_and_action_table(note):
    assert format_timestamp(3_723_000) == "01:02:03"
    output = render_markdown(note)
    assert "## 行动项" in output
    assert "[r1 00:01:00]" in output
```

- [ ] **Step 2: Implement timestamped Markdown rendering**

`render_markdown()` must create sections in this order: execution summary, core themes, decisions, action table, disagreements and open questions, people and terms, recording summaries, and transcript index. Escape pipe characters inside Markdown tables and render evidence as `[recording_id HH:MM:SS]`.

- [ ] **Step 3: Write CLI tests with Typer's `CliRunner`**

Test `doctor` without an API key, without `ffmpeg`, and with both configured. Test `inventory` using a monkeypatched `probe_audio`. Test `run --sample-minutes 20` and assert the orchestrator receives a 20-minute limit rather than processing all assets.

- [ ] **Step 4: Implement commands and explicit approval gates**

```python
# src/asr_notes/cli.py
from pathlib import Path
import typer

app = typer.Typer(no_args_is_help=True)

@app.command()
def doctor(workspace: Path = Path("workspace")) -> None:
    """Validate API credentials, ffmpeg/ffprobe, and writable directories."""

@app.command()
def run(workspace: Path = Path("workspace"), sample_minutes: int | None = None,
        confirm_cloud_upload: bool = typer.Option(False, "--confirm-cloud-upload")) -> None:
    """Run all resumable stages; cloud upload requires explicit confirmation."""
    if not confirm_cloud_upload:
        raise typer.BadParameter("Pass --confirm-cloud-upload after confirming recording policy")
```

Complete each command by composing existing module interfaces; keep provider logic out of CLI code. Print counts and output paths, never complete transcript text or credentials.

- [ ] **Step 5: Write operator documentation**

Document Windows setup, Python environment creation, `ffmpeg` requirement, `.env` creation, supported formats, sample-first commands, full-run command, resume behavior, artifact locations, review flags, and Feishu Markdown import/copy instructions. Include these exact safe commands:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
asr-notes doctor
asr-notes run --sample-minutes 20 --confirm-cloud-upload
asr-notes run --confirm-cloud-upload
```

- [ ] **Step 6: Run complete offline verification**

Run: `python -m pytest -q`

Expected: all tests pass without real network calls.

Run: `python -m ruff check src tests`

Expected: `All checks passed!`.

Run: `python -m compileall -q src tests`

Expected: exit code `0`.

- [ ] **Step 7: Run the representative sample**

After the user places recordings in `workspace/audio`, sets `OPENAI_API_KEY`, confirms upload policy, and verifies the cost/request limit:

Run: `asr-notes run --sample-minutes 20 --confirm-cloud-upload`

Expected: raw ASR JSON, normalized transcript JSON, layered note JSON, and `workspace/notes/final/feishu-notes.md` are created. Manually verify names, numbers, speaker boundaries, decisions, actions, and every evidence timestamp before authorizing the full run.

- [ ] **Step 8: Commit the completed CLI**

```powershell
git add src/asr_notes/render.py src/asr_notes/cli.py tests/test_render.py tests/test_cli.py README.md
git commit -m "feat: deliver resumable ASR-to-Feishu CLI"
```

## Final Acceptance Checklist

- [ ] Re-running the same inputs performs zero duplicate ASR calls.
- [ ] Deleting a final summary regenerates summaries but not raw ASR.
- [ ] Changing one glossary entry invalidates only affected notes and ancestors.
- [ ] A failed chunk leaves other chunks processable and records an actionable error.
- [ ] API key and transcript contents do not appear in normal logs.
- [ ] Facts, decisions, and actions without evidence fail validation.
- [ ] The 20-minute representative sample is manually approved before the six-hour run.
- [ ] The generated Markdown renders correctly when pasted into Feishu.
