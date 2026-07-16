# 云端 ASR 飞书笔记实施计划

> **状态说明：** 本文件是已经完成的基础流水线历史计划。MiMo、DeepSeek、质量智能体、思维导图和表格的当前增量实施以 [`2026-07-16-mimo-deepseek-quality-pipeline.md`](2026-07-16-mimo-deepseek-quality-pipeline.md) 为准。

> **供智能体执行者使用：** 必须使用子技能 `superpowers:subagent-driven-development`（推荐）或 `superpowers:executing-plans`，逐项实施本计划。各步骤使用复选框（`- [ ]`）跟踪状态。

**目标：** 构建一个可断点续跑的 Python CLI，通过 MiMo ASR 批量转写长录音，并使用 DeepSeek 生成带块级证据引用、思维导图和表格的飞书 Markdown 笔记。

**架构：** 使用清单驱动的流水线，将每个阶段持久化为 JSON：录音清单、音频分块、不可变 ASR 响应、规范化转写片段、片段笔记、单场录音笔记以及跨录音总笔记。每个阶段使用输入哈希和明确状态，使重复运行能够跳过已完成工作，并在不重复支付 ASR 费用的情况下重新生成下游产物。

**技术栈：** Python 3.11+、OpenAI 兼容 Python SDK、Pydantic 2、Typer、python-dotenv、pytest、Ruff，以及可从 `PATH` 调用的外部 `ffmpeg`/`ffprobe`。

## 全局约束

- 默认 ASR 模型为 `mimo-v2.5-asr`，Base URL 为 `https://api.xiaomimimo.com/v1`，默认切块为 5 分钟。
- 默认笔记模型为 `deepseek-v4-pro`，Base URL 为 `https://api.deepseek.com`。
- MiMo 与 DeepSeek 分别使用 `MIMO_API_KEY` 和 `DEEPSEEK_API_KEY`，只能从环境变量或已被忽略的本地 `.env` 文件读取。
- 原始 ASR 响应不可变，绝不能被覆盖。
- MiMo 未提供的逐句时间戳、置信度和说话人标签不得伪造；最终笔记中的每条事实、决策和行动项必须至少保留一个录音块级时间范围引用。
- 每次 DeepSeek 输出先经过确定性校验，失败时最多修正两次；最终笔记额外经过一次独立审稿。
- 思维导图和表格由模型输出结构化数据，再由本地渲染器生成 Mermaid、缩进树和 Markdown 表格。
- 达到配置的费用或请求预算后，停止创建新请求。
- 首次端到端运行先处理具有代表性的 20–30 分钟样本，再处理完整六小时录音。
- 第一版输出 Markdown，不登录飞书，也不直接写入飞书。
- 最终笔记的内容组织和视觉层级必须以[《第二周（1）笔记》](https://my.feishu.cn/wiki/YWKZwCn5lisNigk4dr4cksu4n3c?from=from_copylink)为排版参考，不沿用通用会议纪要模板。
- 文档开头依次使用：一级主标题、课程/录音时间与主题说明、带 `📌` 标识的核心摘要提示块；摘要需要先给出整场内容的理解框架和核心链路。
- 主体章节使用中文序号标题（如 `一、课程总览`），子章节使用阿拉伯数字标题（如 `1. 核心概念`），保证飞书能够根据标题层级生成清晰目录。
- 每个主题优先采用“简短解释段落 → 要点列表或表格 → 必要时的结论提示块”结构；比较关系、流程、分类和术语速查优先使用带明确表头的表格。
- 关键判断、易错点和最终结论使用带 `❗` 标识的强调提示块；重点术语使用粗体突出，不依赖连续大段文字表达层级。
- 当原始内容存在清晰的流程、层级或因果关系时，可加入简洁流程图；不得为了模仿参考文档而凭空生成与录音无关的图示。
- Markdown 无法完整表达飞书原生色彩、画板或提示块时，必须保持相同的信息层级，并分别使用粗体、Markdown 表格、Mermaid 图和带 emoji 的引用块进行兼容降级。

## 文件映射

```text
pyproject.toml                         # 包元数据、依赖、CLI 和测试配置
.env.example                           # 不含密钥的必需环境变量示例
.gitignore                             # 密钥、本地工作区和缓存的忽略规则
src/asr_notes/config.py                # 经校验的应用配置
src/asr_notes/models.py                # 共享 Pydantic 数据契约
src/asr_notes/storage.py               # 原子 JSON 读写和输入哈希
src/asr_notes/inventory.py             # 音频发现和 ffprobe 元数据
src/asr_notes/audio.py                 # 分块规划和 ffmpeg 提取
src/asr_notes/asr_client.py            # 云端 ASR 适配器
src/asr_notes/transcribe.py            # 可恢复的 ASR 编排
src/asr_notes/cleaning.py              # 基于术语表的确定性转写清洗
src/asr_notes/note_client.py           # 结构化文本模型调用
src/asr_notes/summarize.py             # 片段、单场和最终分层摘要
src/asr_notes/render.py                # 飞书兼容 Markdown 渲染
src/asr_notes/cli.py                   # 用户命令和阶段组合
tests/                                 # 与模块对应的单元测试和契约测试
```

---

### 任务 1：项目基础与持久化契约

**文件：**
- 新建：`pyproject.toml`
- 新建：`.env.example`
- 新建：`.gitignore`
- 新建：`src/asr_notes/__init__.py`
- 新建：`src/asr_notes/config.py`
- 新建：`src/asr_notes/models.py`
- 新建：`src/asr_notes/storage.py`
- 新建：`tests/test_config.py`
- 新建：`tests/test_storage.py`

**接口：**
- 输入：环境变量和本地 JSON 路径。
- 输出：供后续任务使用的 `Settings.load()`、`TranscriptSegment`、`EvidenceRef`、`atomic_write_json()`、`read_json()` 和 `sha256_file()`。

- [ ] **步骤 1：编写失败的配置与存储测试**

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

- [ ] **步骤 2：运行测试并确认导入失败**

运行：`python -m pytest tests/test_config.py tests/test_storage.py -q`

预期：测试收集阶段失败，并出现 `ModuleNotFoundError: No module named 'asr_notes'`。

- [ ] **步骤 3：添加包元数据和依赖**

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

- [ ] **步骤 4：实现配置、数据契约和原子存储**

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

- [ ] **步骤 5：运行基础检查**

运行：`python -m pytest tests/test_config.py tests/test_storage.py -q`

预期：`3 passed`。

运行：`python -m ruff check src tests`

预期：修正 Ruff 报告的导入格式后，输出 `All checks passed!`。

- [ ] **步骤 6：目录初始化为 Git 仓库后提交基础功能**

```powershell
git add pyproject.toml .env.example .gitignore src/asr_notes tests/test_config.py tests/test_storage.py
git commit -m "feat: add ASR notes project foundation"
```

### 任务 2：音频清单与确定性分块

**文件：**
- 新建：`src/asr_notes/inventory.py`
- 新建：`src/asr_notes/audio.py`
- 新建：`tests/test_inventory.py`
- 新建：`tests/test_audio.py`

**接口：**
- 输入：`Settings.workspace`、`sha256_file()` 以及 `workspace/audio` 下的音频文件。
- 输出：`probe_audio(path) -> AudioAsset`、`build_inventory(audio_dir) -> list[AudioAsset]`、`plan_chunks(asset, max_minutes) -> list[AudioChunk]` 和 `extract_chunk(chunk, output_path)`。

- [ ] **步骤 1：为支持的文件、重复哈希和分块偏移编写测试**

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

- [ ] **步骤 2：运行测试并确认模块缺失**

运行：`python -m pytest tests/test_inventory.py tests/test_audio.py -q`

预期：由于 `asr_notes.audio` 和 `asr_notes.inventory` 尚不存在，测试收集失败。

- [ ] **步骤 3：实现数据契约、文件发现、ffprobe 探测和分块规划**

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

- [ ] **步骤 4：运行音频清单测试**

运行：`python -m pytest tests/test_inventory.py tests/test_audio.py -q`

预期：`2 passed`。

- [ ] **步骤 5：提交音频准备功能**

```powershell
git add src/asr_notes/inventory.py src/asr_notes/audio.py tests/test_inventory.py tests/test_audio.py
git commit -m "feat: inventory and chunk long recordings"
```

### 任务 3：可恢复的云端说话人分离转写

**文件：**
- 新建：`src/asr_notes/asr_client.py`
- 新建：`src/asr_notes/transcribe.py`
- 新建：`tests/test_asr_client.py`
- 新建：`tests/test_transcribe.py`

**接口：**
- 输入：已提取的 WAV 分块、`Settings.asr_model` 和 `Settings.max_api_requests`。
- 输出：`AsrClient.transcribe(path: Path) -> dict`、`normalize_response(recording_id: str, chunk_id: str, offset_ms: int, raw: dict) -> list[TranscriptSegment]`，以及不可变的 `workspace/transcripts/raw/<chunk_id>.json` 文件。

- [ ] **步骤 1：使用假 ASR 客户端编写契约测试**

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

- [ ] **步骤 2：运行测试并确认编排模块缺失**

运行：`python -m pytest tests/test_transcribe.py -q`

预期：导入 `asr_notes.transcribe` 失败。

- [ ] **步骤 3：实现 SDK 适配器和无损响应序列化**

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

- [ ] **步骤 4：运行测试，再添加 429 和 5xx 重试分类测试**

运行：`python -m pytest tests/test_asr_client.py tests/test_transcribe.py -q`

预期：所有测试通过；重试测试验证 429/5xx 最多重试三次，而 401 立即失败。使用可注入、可测试的 `sleep` 回调实现有界指数退避。

- [ ] **步骤 5：增加请求预算限制**

添加 `RequestBudget(limit: int)` 对象；当计数达到上限时，`consume()` 在 API 调用前抛出 `BudgetExceeded`。使用上限 `1` 和两个未完成分块进行测试，预期得到一个原始响应并出现一次 `BudgetExceeded`。

- [ ] **步骤 6：提交云端转写功能**

```powershell
git add src/asr_notes/asr_client.py src/asr_notes/transcribe.py tests/test_asr_client.py tests/test_transcribe.py
git commit -m "feat: add resumable diarized cloud transcription"
```

### 任务 4：确定性清洗与复核标记

**文件：**
- 新建：`src/asr_notes/cleaning.py`
- 新建：`tests/test_cleaning.py`
- 新建：`workspace/glossary/example.json`

**接口：**
- 输入：`list[TranscriptSegment]` 和精确替换术语表。
- 输出：保留 `text_raw` 的清洗片段，以及针对不确定说话人、低置信度、人名、日期和数字表达的复核标记。

- [ ] **步骤 1：编写失败的非破坏性清洗测试**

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

- [ ] **步骤 2：运行失败测试**

运行：`python -m pytest tests/test_cleaning.py -q`

预期：导入 `asr_notes.cleaning` 失败。

- [ ] **步骤 3：实现精确替换和显式标记**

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

- [ ] **步骤 4：运行测试并提交**

运行：`python -m pytest tests/test_cleaning.py -q`

预期：所有清洗测试通过。

```powershell
git add src/asr_notes/cleaning.py tests/test_cleaning.py workspace/glossary/example.json
git commit -m "feat: add non-destructive transcript cleaning"
```

### 任务 5：分层结构化笔记

**文件：**
- 新建：`src/asr_notes/note_client.py`
- 新建：`src/asr_notes/summarize.py`
- 新建：`tests/test_note_client.py`
- 新建：`tests/test_summarize.py`

**接口：**
- 输入：清洗后的转写片段和下一级 `StructuredNote` 文件。
- 输出：片段级、单场录音级和最终 `StructuredNote` JSON 文件；每个重要条目都包含证据引用。

- [ ] **步骤 1：编写失败的证据校验测试**

```python
from asr_notes.summarize import validate_evidence
from asr_notes.models import NoteItem

def test_fact_without_evidence_is_rejected():
    item = NoteItem(kind="fact", text="预算已批准", evidence=[])
    errors = validate_evidence([item])
    assert errors == ["fact must include evidence: 预算已批准"]
```

- [ ] **步骤 2：运行测试并确认摘要模块缺失**

运行：`python -m pytest tests/test_note_client.py tests/test_summarize.py -q`

预期：导入 `asr_notes.summarize` 失败。

- [ ] **步骤 3：实现证据校验边界**

```python
# src/asr_notes/summarize.py
from asr_notes.models import NoteItem

REQUIRES_EVIDENCE = {"fact", "decision", "action"}

def validate_evidence(items: list[NoteItem]) -> list[str]:
    return [f"{item.kind} must include evidence: {item.text}"
            for item in items if item.kind in REQUIRES_EVIDENCE and not item.evidence]
```

- [ ] **步骤 4：实现结构化模型调用**

使用已安装 SDK 支持的官方结构化输出解析方法创建 `NoteClient.create_note(stage, payload) -> StructuredNote`。系统提示词必须明确：不得虚构事实；显式标记推断；保留传入的证据 ID；将不确定数据写入 `review_flags`。编码前根据已安装 OpenAI SDK 文档核对准确方法；测试注入返回有效 `StructuredNote` 的假客户端，因此 pytest 不发起网络请求。

- [ ] **步骤 5：实现三层确定性编排**

添加以下缓存辅助函数和编排函数：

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

每个函数都计算其规范 JSON 输入的 SHA-256 哈希，并将哈希保存在输出旁边。哈希一致时复用之前的输出；哈希变化时只重新生成该节点及其上层节点。测试使用两条录音并修改其中一个片段，验证只有对应单场摘要和最终摘要会再次调用模型。

- [ ] **步骤 6：运行笔记测试并提交**

运行：`python -m pytest tests/test_note_client.py tests/test_summarize.py -q`

预期：证据拒绝、缓存复用和选择性失效测试通过。

```powershell
git add src/asr_notes/note_client.py src/asr_notes/summarize.py tests/test_note_client.py tests/test_summarize.py
git commit -m "feat: generate evidence-linked hierarchical notes"
```

### 任务 6：飞书 Markdown 渲染器与 CLI

**文件：**
- 新建：`src/asr_notes/render.py`
- 新建：`src/asr_notes/cli.py`
- 新建：`tests/test_render.py`
- 新建：`tests/test_cli.py`
- 新建：`README.md`

**接口：**
- 输入：流水线配置、音频目录和最终 `StructuredNote`。
- 输出：`workspace/notes/final/feishu-notes.md`，以及 `doctor`、`inventory`、`transcribe`、`summarize`、`render` 和 `run` 命令。

- [ ] **步骤 1：编写失败的 Markdown 渲染测试**

```python
from asr_notes.render import format_timestamp, render_markdown

def test_timestamp_and_action_table(note):
    assert format_timestamp(3_723_000) == "01:02:03"
    output = render_markdown(note)
    assert "## 行动项" in output
    assert "[r1 00:01:00]" in output
```

- [ ] **步骤 2：实现带时间戳的 Markdown 渲染**

`render_markdown()` 必须按以下顺序创建章节：执行摘要、核心主题、决策、行动项表格、分歧与未决问题、人物和术语、单场录音摘要以及转写索引。转义 Markdown 表格中的竖线字符，并将证据渲染为 `[recording_id HH:MM:SS]`。

- [ ] **步骤 3：使用 Typer 的 `CliRunner` 编写 CLI 测试**

分别测试 `doctor` 缺少 API 密钥、缺少 `ffmpeg` 和两者均已配置的情况。使用 monkeypatch 替换 `probe_audio` 来测试 `inventory`。测试 `run --sample-minutes 20`，并断言编排器接收到 20 分钟限制，而不是处理全部录音。

- [ ] **步骤 4：实现命令和显式确认门禁**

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

通过组合现有模块接口完成各命令；供应商逻辑不得进入 CLI 代码。只打印数量和输出路径，绝不打印完整转写文本或凭据。

- [ ] **步骤 5：编写操作文档**

记录 Windows 安装、Python 环境创建、`ffmpeg` 要求、`.env` 创建、支持格式、样本优先命令、完整运行命令、断点续跑行为、产物位置、复核标记以及飞书 Markdown 导入/复制说明。包含以下准确且安全的命令：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
asr-notes doctor
asr-notes run --sample-minutes 20 --confirm-cloud-upload
asr-notes run --confirm-cloud-upload
```

- [ ] **步骤 6：运行完整离线验证**

运行：`python -m pytest -q`

预期：所有测试通过，且不发起真实网络调用。

运行：`python -m ruff check src tests`

预期：`All checks passed!`。

运行：`python -m compileall -q src tests`

预期：退出码为 `0`。

- [ ] **步骤 7：运行代表性样本**

用户将录音放入 `workspace/audio`、设置 `OPENAI_API_KEY`、确认上传政策并核对费用/请求上限后：

运行：`asr-notes run --sample-minutes 20 --confirm-cloud-upload`

预期：生成原始 ASR JSON、规范化转写 JSON、分层笔记 JSON 和 `workspace/notes/final/feishu-notes.md`。授权完整运行前，人工核对人名、数字、说话人边界、决策、行动项和每个证据时间戳。

- [ ] **步骤 8：提交完成的 CLI**

```powershell
git add src/asr_notes/render.py src/asr_notes/cli.py tests/test_render.py tests/test_cli.py README.md
git commit -m "feat: deliver resumable ASR-to-Feishu CLI"
```

## 最终验收清单

- [ ] 对相同输入重复运行时，不产生重复 ASR 调用。
- [ ] 删除最终摘要后，只重新生成摘要，不重新调用原始 ASR。
- [ ] 修改一个术语表条目时，只使受影响的笔记及其上层节点失效。
- [ ] 单个分块失败后，其他分块仍可继续处理，并记录可操作的错误信息。
- [ ] API 密钥和转写内容不出现在普通日志中。
- [ ] 缺少证据的事实、决策和行动项无法通过校验。
- [ ] 完整六小时运行前，20 分钟代表性样本已经人工批准。
- [ ] 生成的 Markdown 粘贴到飞书后能正确渲染。
