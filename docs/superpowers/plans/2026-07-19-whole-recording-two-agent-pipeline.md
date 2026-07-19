# 整段录音双智能体汇总笔记实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让 `data` 的一个一级子文件夹中的多份录音分别整段转写，通过清洗分析智能体与汇总写作智能体生成一份以文件夹命名的飞书笔记。

**Architecture:** 新增来源任务解析和独立的整段批处理流水线，保留旧分块代码但不让新 `run --source` 路径调用。清洗智能体逐录音生成清洗文本和结构化交接包；写作智能体先基于交接包规划提纲，再按章节读取相关段落，最终组装并交给独立审稿角色。所有阶段使用输入哈希、模型和提示词版本建立缓存。

**Tech Stack:** Python 3.11+、Typer、Pydantic 2、OpenAI Python SDK、MiMo `mimo-v2.5-asr`、DeepSeek `deepseek-v4-pro`、FFprobe、pytest、Ruff。

## Global Constraints

- 输入必须是项目根目录 `data` 下的直接一级子文件夹。
- 一个 `data` 一级子文件夹只生成一份多录音汇总笔记。
- 每份录音整段调用一次逻辑 ASR 任务，不切块、不重叠、不做静音检测。
- 整段 ASR 失败时不得自动回退到分块识别。
- 清洗分析智能体和汇总写作智能体使用不同提示词、缓存身份和独立请求上下文。
- 清洗分析智能体一次只处理一份录音；汇总写作智能体先生成提纲，再按章节读取相关段落。
- 独立审稿角色不参与清洗和正文创作，不使用录音外知识判断事实正误。
- 最终输出固定为 `feishu-notes/<源文件夹名>笔记.md`。
- 缺少任一录音转写或下游阶段失败时不得生成或覆盖部分笔记。
- 只有显式传入 `--confirm-cloud-upload` 才允许调用真实云端接口。
- 验收目标必须真实存在于 `feishu-notes/7.11-7.12笔记.md`。
- 排版参考 `https://my.feishu.cn/wiki/YWKZwCn5lisNigk4dr4cksu4n3c?from=from_copylink`。
- 不得把 API Key、`data`、`workspace` 或 `feishu-notes` 提交到 Git。

## File Structure

- Create: `src/asr_notes/source_job.py` — 校验 `data` 一级子文件夹并推导隔离工作目录和最终输出路径。
- Create: `src/asr_notes/agent_models.py` — 清洗段落、交接包、批次提纲和章节草稿模型。
- Create: `src/asr_notes/json_agent.py` — DeepSeek 类型化 JSON 调用、修正、尝试记录和缓存身份基础设施。
- Create: `src/asr_notes/two_agent_pipeline.py` — 整段 ASR、逐录音清洗、提纲、章节、组装、审稿和原子输出编排。
- Create: `tests/test_source_job.py` — 来源路径和输出命名测试。
- Create: `tests/test_json_agent.py` — 类型化调用、上下文隔离和修正测试。
- Create: `tests/test_two_agent_pipeline.py` — 多录音单笔记、缓存、失败和双智能体边界测试。
- Modify: `src/asr_notes/transcribe.py` — 增加整段录音缓存和规范化接口。
- Modify: `src/asr_notes/note_client.py` — 公开独立审稿入口，供新流水线复用现有审稿约束。
- Modify: `src/asr_notes/cli.py` — 新增 `--source` 并把新路径接到整段双智能体流水线。
- Modify: `src/asr_notes/config.py` — 增加提示词版本所需配置时保持现有模型默认值。
- Modify: `src/asr_notes/models.py` — 只保留通用证据/最终笔记模型；智能体专用模型放入新文件。
- Modify: `.gitignore` — 忽略 `feishu-notes/`。
- Modify: `README.md` — 更新输入、命令、缓存和输出说明。
- Modify: `新增录音操作说明.md` — 改为 `data/<文件夹>` 的 Windows 操作流程。
- Modify: `macOS操作说明.md` — 改为 `data/<文件夹>` 的 macOS 操作流程。

---

### Task 1: 来源任务与安全路径

**Files:**
- Create: `src/asr_notes/source_job.py`
- Create: `tests/test_source_job.py`
- Modify: `.gitignore`

**Interfaces:**
- Consumes: 项目根目录、用户传入的 `source: Path`。
- Produces: `SourceJob(source_dir: Path, name: str, workspace: Path, output_path: Path)`；`resolve_source_job(source: Path, project_root: Path = Path(".")) -> SourceJob`。

- [ ] **Step 1: 写来源路径失败测试**

```python
from pathlib import Path

import pytest

from asr_notes.source_job import resolve_source_job


def test_source_must_be_direct_child_of_data(tmp_path: Path) -> None:
    nested = tmp_path / "data" / "7.11-7.12" / "nested"
    nested.mkdir(parents=True)
    with pytest.raises(ValueError, match="data 的一级子文件夹"):
        resolve_source_job(nested, tmp_path)


def test_source_job_derives_workspace_and_note_path(tmp_path: Path) -> None:
    source = tmp_path / "data" / "7.11-7.12"
    source.mkdir(parents=True)
    job = resolve_source_job(source, tmp_path)
    assert job.name == "7.11-7.12"
    assert job.workspace == tmp_path / "workspace" / "7.11-7.12"
    assert job.output_path == tmp_path / "feishu-notes" / "7.11-7.12笔记.md"
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/test_source_job.py -q`

Expected: FAIL，提示 `asr_notes.source_job` 不存在。

- [ ] **Step 3: 实现来源任务**

```python
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class SourceJob:
    source_dir: Path
    name: str
    workspace: Path
    output_path: Path


def resolve_source_job(source: Path, project_root: Path = Path(".")) -> SourceJob:
    root = project_root.resolve()
    data_root = (root / "data").resolve()
    source_dir = source.resolve()
    if not source_dir.is_dir() or source_dir.parent != data_root:
        raise ValueError("--source 必须是 data 的一级子文件夹")
    name = source_dir.name
    if name in {".", ".."} or INVALID_NAME.search(name) or name.rstrip(". ") != name:
        raise ValueError("源文件夹名不能安全用作输出文件名")
    return SourceJob(
        source_dir=source_dir,
        name=name,
        workspace=root / "workspace" / name,
        output_path=root / "feishu-notes" / f"{name}笔记.md",
    )
```

- [ ] **Step 4: 忽略最终产物目录**

在 `.gitignore` 增加：

```gitignore
feishu-notes/
```

- [ ] **Step 5: 运行来源测试**

Run: `python -m pytest tests/test_source_job.py -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```powershell
git add src/asr_notes/source_job.py tests/test_source_job.py .gitignore
git commit -m "feat: resolve data folder note jobs"
```

### Task 2: 整段录音 ASR 与缓存

**Files:**
- Modify: `src/asr_notes/transcribe.py`
- Modify: `tests/test_transcribe.py`

**Interfaces:**
- Consumes: `AudioAsset`、原始录音路径、`TranscriptionClient`、`RequestBudget`、隔离工作目录。
- Produces: `transcribe_recording(asset: AudioAsset, workspace: Path, client: TranscriptionClient, budget: RequestBudget) -> list[TranscriptSegment]`。

- [ ] **Step 1: 写整段调用和缓存测试**

```python
def test_transcribe_recording_sends_original_file_once_and_reuses_cache(tmp_path: Path) -> None:
    audio = tmp_path / "meeting.mp3"
    audio.write_bytes(b"whole recording")
    asset = AudioAsset(id="r-abc", path=audio, sha256="abc", duration_ms=7_200_000)
    client = FakeTranscriptionClient("完整转写")
    budget = RequestBudget(10)

    first = transcribe_recording(asset, tmp_path / "workspace", client, budget)
    second = transcribe_recording(asset, tmp_path / "workspace", client, budget)

    assert client.paths == [audio]
    assert first == second
    assert first[0].start_ms == 0
    assert first[0].end_ms == 7_200_000
    assert first[0].chunk_id == "r-abc-whole"
    assert budget.used == 1
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/test_transcribe.py::test_transcribe_recording_sends_original_file_once_and_reuses_cache -q`

Expected: FAIL，提示 `transcribe_recording` 不存在。

- [ ] **Step 3: 实现整段转写**

```python
def transcribe_recording(
    asset: AudioAsset,
    workspace: Path,
    client: TranscriptionClient,
    budget: RequestBudget,
) -> list[TranscriptSegment]:
    raw_path = workspace / "transcripts" / "raw" / f"{asset.id}.json"
    if raw_path.exists():
        raw = read_json(raw_path)
    else:
        budget.consume()
        raw = client.transcribe(asset.path)
        atomic_write_json(raw_path, raw)
    return normalize_response(
        asset.id,
        f"{asset.id}-whole",
        0,
        raw,
        asset.duration_ms,
    )
```

- [ ] **Step 4: 增加缓存身份侧车文件**

把缓存命中条件扩展为音频哈希、模型身份和 `whole-recording-v1` 策略一致；不满足时调用 ASR 并原子替换缓存元数据。测试模型或策略变化会触发一次新调用。

- [ ] **Step 5: 运行转写测试**

Run: `python -m pytest tests/test_transcribe.py tests/test_asr_client.py -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```powershell
git add src/asr_notes/transcribe.py tests/test_transcribe.py
git commit -m "feat: transcribe complete recordings"
```

### Task 3: 双智能体结构化模型

**Files:**
- Create: `src/asr_notes/agent_models.py`
- Create: `tests/test_agent_models.py`

**Interfaces:**
- Produces: `CleanParagraph`、`IndexedClaim`、`ContentIndexEntry`、`CleanerResult`、`RecordingHandoff`、`OutlineSection`、`BatchOutline`、`SectionDraft`。

- [ ] **Step 1: 写模型约束测试**

```python
import pytest
from pydantic import ValidationError

from asr_notes.agent_models import BatchOutline, CleanerResult


def test_cleaner_result_requires_paragraph_ids_in_handoff() -> None:
    with pytest.raises(ValidationError):
        CleanerResult.model_validate(
            {
                "recording_id": "r-1",
                "filename": "one.mp3",
                "paragraphs": [{"paragraph_id": "r-1:p0001", "text": "内容"}],
                "handoff": {
                    "recording_id": "r-1",
                    "filename": "one.mp3",
                    "content_index": [{"topic": "主题", "summary": "摘要", "paragraph_ids": []}],
                },
            }
        )


def test_outline_section_requires_stable_section_id() -> None:
    outline = BatchOutline.model_validate(
        {
            "title": "总主题",
            "themes": ["主题"],
            "sections": [
                {
                    "section_id": "s0001",
                    "title": "章节",
                    "purpose": "解释章节",
                    "recording_ids": ["r-1"],
                    "paragraph_ids": ["r-1:p0001"],
                }
            ],
        }
    )
    assert outline.sections[0].section_id == "s0001"
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/test_agent_models.py -q`

Expected: FAIL，提示模型模块不存在。

- [ ] **Step 3: 实现严格 Pydantic 模型**

使用 `Field(min_length=1)` 约束标题、文本、主题、段落 ID 和来源列表；`CleanerResult` 同时包含清洗段落和交接包；`SectionDraft` 包含章节 ID、标题、`NoteItem` 列表和复核标记，但不允许生成最终思维导图或表格。

- [ ] **Step 4: 运行模型测试**

Run: `python -m pytest tests/test_agent_models.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add src/asr_notes/agent_models.py tests/test_agent_models.py
git commit -m "feat: define two-agent handoff models"
```

### Task 4: 类型化 JSON 智能体基础设施

**Files:**
- Create: `src/asr_notes/json_agent.py`
- Create: `tests/test_json_agent.py`

**Interfaces:**
- Consumes: DeepSeek SDK、`RequestBudget`、Pydantic 输出类型、角色提示词、提示词版本、工作目录。
- Produces: `JsonAgent.create(model_type: type[ModelT], stage: str, payload: object) -> ModelT`；每次调用是无聊天历史的独立请求。

- [ ] **Step 1: 写上下文隔离和修正测试**

```python
def test_json_agent_uses_fresh_messages_for_each_call(tmp_path: Path) -> None:
    sdk = FakeSdk([valid_cleaner_json(), valid_cleaner_json(recording_id="r-2")])
    agent = JsonAgent(
        sdk=sdk,
        model="deepseek-v4-pro",
        role="cleaner",
        prompt_version="cleaner-v1",
        workspace=tmp_path,
        budget=RequestBudget(10),
    )
    agent.create(CleanerResult, "clean-r-1", {"recording_id": "r-1", "text": "一"})
    agent.create(CleanerResult, "clean-r-2", {"recording_id": "r-2", "text": "二"})

    assert len(sdk.calls) == 2
    assert len(sdk.calls[0]["messages"]) == 2
    assert len(sdk.calls[1]["messages"]) == 2
    assert "一" not in sdk.calls[1]["messages"][1]["content"]
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/test_json_agent.py -q`

Expected: FAIL，提示 `JsonAgent` 不存在。

- [ ] **Step 3: 实现无状态类型化调用**

每次 `_completion()` 只构造当前 system 和 user 两条消息，使用 `response_format={"type": "json_object"}`，解析目标 Pydantic 模型；解析失败时最多执行两次同角色受约束修正，并在 `notes/attempts/<role>` 保存输出和错误，不保存 API Key。

- [ ] **Step 4: 加入角色缓存身份**

缓存身份必须包含 `provider`、`model`、`base_url`、`role`、`prompt_version`、目标 schema 和输入哈希。清洗、写作、组装和审稿不得互相命中缓存。

- [ ] **Step 5: 运行智能体基础设施测试**

Run: `python -m pytest tests/test_json_agent.py -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```powershell
git add src/asr_notes/json_agent.py tests/test_json_agent.py
git commit -m "feat: add stateless typed json agents"
```

### Task 5: 清洗分析智能体与交接包

**Files:**
- Create: `src/asr_notes/two_agent_pipeline.py`
- Create: `tests/test_two_agent_pipeline.py`

**Interfaces:**
- Consumes: 一份录音的完整 `TranscriptSegment`、文件名、术语表、cleaner `JsonAgent`。
- Produces: `run_cleaner(recording_id: str, filename: str, transcript: str, workspace: Path, agent: JsonAgent) -> CleanerResult`；保存清洗全文和 `RecordingHandoff`。

- [ ] **Step 1: 写逐录音隔离测试**

```python
def test_cleaner_runs_once_per_recording_and_saves_handoffs(tmp_path: Path) -> None:
    agent = FakeJsonAgent(
        {
            "clean-r-1": cleaner_result("r-1", "one.mp3", "内容一"),
            "clean-r-2": cleaner_result("r-2", "two.mp3", "内容二"),
        }
    )
    results = clean_recordings(
        [("r-1", "one.mp3", "原文一"), ("r-2", "two.mp3", "原文二")],
        tmp_path,
        agent,
    )
    assert [call.stage for call in agent.calls] == ["clean-r-1", "clean-r-2"]
    assert len(results) == 2
    assert (tmp_path / "notes/handoffs/r-1.json").exists()
    assert (tmp_path / "notes/handoffs/r-2.json").exists()
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/test_two_agent_pipeline.py::test_cleaner_runs_once_per_recording_and_saves_handoffs -q`

Expected: FAIL，提示清洗函数不存在。

- [ ] **Step 3: 实现确定性段落编号和清洗调用**

按原文段落顺序生成 `recording_id:p0001` 等稳定 ID，把原文、术语表和允许的段落 ID 传给 cleaner；验证返回交接包中的每个段落 ID 都存在于清洗结果，验证后分别写入 `transcripts/clean` 和 `notes/handoffs`。

- [ ] **Step 4: 实现录音级缓存**

缓存输入包含原始转写、文件名、术语表、cleaner 模型和提示词版本。其他录音变化不得使当前录音清洗缓存失效。

- [ ] **Step 5: 运行清洗测试**

Run: `python -m pytest tests/test_two_agent_pipeline.py -k cleaner -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```powershell
git add src/asr_notes/two_agent_pipeline.py tests/test_two_agent_pipeline.py
git commit -m "feat: add recording cleaner handoffs"
```

### Task 6: 汇总写作智能体的提纲和章节检索

**Files:**
- Modify: `src/asr_notes/two_agent_pipeline.py`
- Modify: `tests/test_two_agent_pipeline.py`

**Interfaces:**
- Consumes: 全部 `RecordingHandoff`、按 ID 索引的清洗段落、writer `JsonAgent`。
- Produces: `build_outline(handoffs, workspace, agent) -> BatchOutline`；`write_sections(outline, handoffs, paragraph_index, workspace, agent) -> list[SectionDraft]`。

- [ ] **Step 1: 写“提纲不接收全文”测试**

```python
def test_outline_receives_handoffs_but_not_cleaned_full_text(tmp_path: Path) -> None:
    agent = FakeJsonAgent({"outline": outline_result()})
    build_outline([handoff("r-1", ["r-1:p0001"])], tmp_path, agent)
    payload = agent.calls[0].payload
    assert payload["handoffs"][0]["recording_id"] == "r-1"
    assert "cleaned_text" not in json.dumps(payload, ensure_ascii=False)
```

- [ ] **Step 2: 写“章节只接收相关段落”测试**

```python
def test_section_writer_receives_only_requested_paragraphs(tmp_path: Path) -> None:
    outline = outline_result(paragraph_ids=["r-1:p0002"])
    paragraph_index = {
        "r-1:p0001": "不相关内容",
        "r-1:p0002": "当前章节证据",
    }
    agent = FakeJsonAgent({"section-s0001": section_result("s0001")})
    write_sections(outline, [handoff("r-1", ["r-1:p0002"])], paragraph_index, tmp_path, agent)
    encoded = json.dumps(agent.calls[0].payload, ensure_ascii=False)
    assert "当前章节证据" in encoded
    assert "不相关内容" not in encoded
```

- [ ] **Step 3: 运行测试并确认失败**

Run: `python -m pytest tests/test_two_agent_pipeline.py -k "outline or section_writer" -q`

Expected: FAIL，提示提纲或章节函数不存在。

- [ ] **Step 4: 实现提纲和引用完整性校验**

提纲只传交接包；验证每个章节的录音 ID 和段落 ID 都真实存在，`section_id` 唯一。非法引用在调用章节写作前失败。

- [ ] **Step 5: 实现按章节独立写作和缓存**

每个章节使用新的 writer 请求，只传当前章节目标、全局提纲摘要、相关交接条目和被引用段落。输出写入 `notes/sections/<section-id>.json`，缓存输入只依赖当前章节相关内容。

- [ ] **Step 6: 运行提纲和章节测试**

Run: `python -m pytest tests/test_two_agent_pipeline.py -k "outline or section" -q`

Expected: PASS。

- [ ] **Step 7: 提交**

```powershell
git add src/asr_notes/two_agent_pipeline.py tests/test_two_agent_pipeline.py
git commit -m "feat: write notes from indexed sections"
```

### Task 7: 最终组装与独立审稿

**Files:**
- Modify: `src/asr_notes/two_agent_pipeline.py`
- Modify: `src/asr_notes/note_client.py`
- Modify: `tests/test_two_agent_pipeline.py`
- Modify: `tests/test_note_client.py`

**Interfaces:**
- Consumes: `BatchOutline`、全部 `SectionDraft`、被最终笔记引用的段落。
- Produces: `assemble_and_review(...) -> StructuredNote`；审稿角色使用独立请求和 `ReviewResult`。

- [ ] **Step 1: 写组装不加载全文测试**

```python
def test_final_assembly_uses_sections_not_all_transcripts(tmp_path: Path) -> None:
    writer = FakeJsonAgent({"assemble": final_note_result()})
    assemble_note(outline_result(), [section_result("s0001")], tmp_path, writer)
    payload = writer.calls[0].payload
    assert "sections" in payload
    assert "transcripts" not in payload
```

- [ ] **Step 2: 写独立审稿输入边界测试**

```python
def test_reviewer_receives_final_note_handoffs_and_cited_evidence_only() -> None:
    reviewer = FakeJsonAgent({"review": {"issues": []}})
    review_final_note(note_with_evidence("r-1:p0002"), handoffs(), paragraph_index(), reviewer)
    encoded = json.dumps(reviewer.calls[0].payload, ensure_ascii=False)
    assert "r-1:p0002" in encoded
    assert "不相关内容" not in encoded
```

- [ ] **Step 3: 运行测试并确认失败**

Run: `python -m pytest tests/test_two_agent_pipeline.py -k "assembly or reviewer" -q`

Expected: FAIL。

- [ ] **Step 4: 实现最终组装和确定性校验**

组装请求只接收提纲和章节草稿，要求最终 `StructuredNote` 包含思维导图和至少一张内容表格；复用 `validate_structured_note()` 验证证据 ID、视觉结构和内容要求。

- [ ] **Step 5: 实现独立审稿与受约束修正**

审稿只传最终笔记、交接包和笔记实际引用的段落。无问题直接返回；有问题时最多执行两次 writer 修正，修正后重新运行本地校验。不得再次调用 cleaner。

- [ ] **Step 6: 运行组装和审稿测试**

Run: `python -m pytest tests/test_two_agent_pipeline.py tests/test_note_client.py -q`

Expected: PASS。

- [ ] **Step 7: 提交**

```powershell
git add src/asr_notes/two_agent_pipeline.py src/asr_notes/note_client.py tests/test_two_agent_pipeline.py tests/test_note_client.py
git commit -m "feat: assemble and review batch notes"
```

### Task 8: 新整段流水线与 CLI

**Files:**
- Modify: `src/asr_notes/two_agent_pipeline.py`
- Modify: `src/asr_notes/cli.py`
- Modify: `tests/test_cli.py`
- Modify: `tests/test_two_agent_pipeline.py`

**Interfaces:**
- Consumes: `SourceJob`、`Settings`、确认上传标志。
- Produces: `run_source_pipeline(job: SourceJob, settings: Settings) -> Path`；CLI `asr-notes run --source PATH --confirm-cloud-upload`。

- [ ] **Step 1: 写多录音单笔记编排测试**

```python
def test_source_pipeline_transcribes_all_recordings_and_returns_one_note(tmp_path: Path) -> None:
    job = make_source_job(tmp_path, ["01.mp3", "02.mp3"])
    result = run_source_pipeline(job, fake_settings(job.workspace), clients=fake_clients())
    assert result == tmp_path / "feishu-notes" / f"{job.name}笔记.md"
    assert len(list((job.workspace / "transcripts/raw").glob("*.json"))) == 2
    assert len(list((job.workspace / "notes/handoffs").glob("*.json"))) == 2
    assert result.exists()
```

- [ ] **Step 2: 写失败不输出部分笔记测试**

```python
def test_one_recording_failure_does_not_write_or_replace_final_note(tmp_path: Path) -> None:
    job = make_source_job(tmp_path, ["01.mp3", "02.mp3"])
    job.output_path.parent.mkdir(parents=True)
    job.output_path.write_text("旧的有效笔记", encoding="utf-8")
    with pytest.raises(PipelineFailed):
        run_source_pipeline(job, fake_settings(job.workspace), clients=failing_second_asr())
    assert job.output_path.read_text(encoding="utf-8") == "旧的有效笔记"
```

- [ ] **Step 3: 写 CLI 上传确认和 source 参数测试**

```python
def test_run_requires_source_and_cloud_confirmation() -> None:
    result = runner.invoke(app, ["run", "--source", "data/7.11-7.12"])
    assert result.exit_code != 0
    assert "--confirm-cloud-upload" in result.output
```

- [ ] **Step 4: 运行测试并确认失败**

Run: `python -m pytest tests/test_two_agent_pipeline.py tests/test_cli.py -q`

Expected: FAIL。

- [ ] **Step 5: 实现完整编排**

顺序固定为：解析来源任务、清单、整段 ASR、全部录音成功检查、逐录音 cleaner、提纲、章节、组装、审稿、渲染临时文件、原子替换最终文件。共享一个 `RequestBudget`。

- [ ] **Step 6: 修改 CLI**

`run`、`inventory`、`transcribe`、`summarize` 和 `render` 增加 `--source`。新 `run --source` 调用 `run_source_pipeline`；未提供 `--source` 时不得扫描或上传 `data` 下全部目录。旧 `--workspace` 路径只作为兼容命令保留，不作为文档推荐路径。

- [ ] **Step 7: 运行流水线与 CLI 测试**

Run: `python -m pytest tests/test_two_agent_pipeline.py tests/test_cli.py -q`

Expected: PASS。

- [ ] **Step 8: 提交**

```powershell
git add src/asr_notes/two_agent_pipeline.py src/asr_notes/cli.py tests/test_two_agent_pipeline.py tests/test_cli.py
git commit -m "feat: run whole-recording source folders"
```

### Task 9: 操作文档迁移

**Files:**
- Modify: `README.md`
- Modify: `新增录音操作说明.md`
- Modify: `macOS操作说明.md`

**Interfaces:**
- Consumes: Task 8 的正式 CLI。
- Produces: Windows 和 macOS 可直接执行的新操作说明。

- [ ] **Step 1: 更新 README**

删除“复制到 `workspace/audio`”作为推荐流程，改为：

```text
data/<笔记名称>/录音文件
asr-notes run --source "data/<笔记名称>" --confirm-cloud-upload
feishu-notes/<笔记名称>笔记.md
```

明确每份录音整段转写、一个文件夹一份汇总笔记、两个主智能体、失败不自动分块。

- [ ] **Step 2: 更新 Windows 操作说明**

使用 PowerShell 示例创建 `data\7.11-7.12`、复制多份录音、运行 `--source`、打开 `feishu-notes\7.11-7.12笔记.md`。

- [ ] **Step 3: 更新 macOS 操作说明**

使用 `mkdir -p`、`cp`、相同 `--source` 参数和 `open "feishu-notes/7.11-7.12笔记.md"`。

- [ ] **Step 4: 检查过时说明和密钥**

Run: `rg -n "workspace/audio|workspace\\audio|sample-minutes" README.md 新增录音操作说明.md macOS操作说明.md`

Expected: 只允许出现在“旧版兼容”或“已弃用”说明中，不得作为推荐步骤。

Run: `rg -n "sk-[A-Za-z0-9]{12,}" --glob "*.md" .`

Expected: 无输出。

- [ ] **Step 5: 提交**

```powershell
git add README.md 新增录音操作说明.md macOS操作说明.md
git commit -m "docs: explain whole-recording folder workflow"
```

### Task 10: 全量自动化验证

**Files:**
- Modify: 仅修改验证中发现问题所对应的源文件和测试。

**Interfaces:**
- Produces: 全部测试、静态检查和语法检查通过的候选版本。

- [ ] **Step 1: 运行完整测试**

Run: `python -m pytest -q`

Expected: 全部测试通过，0 failed。

- [ ] **Step 2: 运行 Ruff**

Run: `python -m ruff check src tests`

Expected: `All checks passed!`

- [ ] **Step 3: 运行语法检查**

Run: `python -m compileall -q src tests`

Expected: 退出码 0。

- [ ] **Step 4: 检查 Git 差异和敏感信息**

Run: `git diff --check`

Expected: 无输出。

Run: `git status --short`

Expected: 只包含本任务预期文件，或者在提交后无输出。

- [ ] **Step 5: 提交验证修正**

如验证修正产生代码变化，按实际文件提交：

```powershell
git add src tests
git commit -m "fix: close whole-recording pipeline gaps"
```

### Task 11: 真实 `7.11-7.12` 云端验收

**Files:**
- Runtime input: `data/7.11-7.12/`
- Runtime cache: `workspace/7.11-7.12/`
- Runtime output: `feishu-notes/7.11-7.12笔记.md`

**Interfaces:**
- Consumes: 5 份真实录音、MiMo 和 DeepSeek API Key、云端上传确认。
- Produces: 一份真实多录音汇总笔记和完整审计缓存。

- [ ] **Step 1: 环境和清单预检**

Run: `asr-notes doctor`

Expected: `环境检查通过`。

Run: `asr-notes inventory --source "data/7.11-7.12"`

Expected: 发现 5 个唯一录音，总时长约 695.27 分钟。

- [ ] **Step 2: 检查请求预算**

确认 `.env` 中 `MAX_API_REQUESTS` 足以覆盖 `13 + N` 正常请求、修正和失败重试；不得输出或提交 `.env` 内容。

- [ ] **Step 3: 执行真实流水线**

Run: `asr-notes run --source "data/7.11-7.12" --confirm-cloud-upload`

Expected: 返回 `feishu-notes/7.11-7.12笔记.md`。如果供应商拒绝长文件、超时或输出截断，保留错误证据并报告，不得静默分块或伪造通过。

- [ ] **Step 4: 验证缓存和错误状态**

确认：

```text
workspace/7.11-7.12/transcripts/raw/        5 份非空响应
workspace/7.11-7.12/transcripts/clean/      5 份非空清洗结果
workspace/7.11-7.12/notes/handoffs/         5 份交接包
workspace/7.11-7.12/notes/outline.json      1 份提纲
workspace/7.11-7.12/notes/sections/         至少 1 份章节
workspace/7.11-7.12/notes/reviews/          至少 1 份审稿记录
workspace/7.11-7.12/logs/transcription-errors.json  空数组
```

- [ ] **Step 5: 验证最终文件**

Run: `Test-Path -LiteralPath "feishu-notes\7.11-7.12笔记.md"`

Expected: `True`。

人工检查最终笔记包含摘要、覆盖 5 份录音的主题章节、思维导图、内容表格、证据来源和人工复核提示；抽查开头、中间和结尾内容，确认没有明显整段截断。

- [ ] **Step 6: 最终 Git 检查**

Run: `git status --short`

Expected: 无输出；运行时的 `workspace`、`data` 和 `feishu-notes` 均被忽略。
