# 6.5 MiB 重叠切片 ASR 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将每批长录音切成不超过 6.5 MiB、相邻重叠 30 秒的音频片段，逐片转写并衔接为录音全文，再通过现有双智能体生成一份批次飞书笔记。

**Architecture:** 扩展 `SourceJob` 统一推导切片、转写、正式产物、审稿和日志路径；新增面向文件大小的切片模块与逐片 ASR 编排；使用保守文本重叠匹配组合同一录音的片段。现有 cleaner、writer 和最终 NoteClient 保持职责不变，只迁移存储路径和输入来源。

**Tech Stack:** Python 3.11+、Typer、Pydantic 2、FFmpeg/FFprobe、OpenAI Python SDK、MiMo `mimo-v2.5-asr`、DeepSeek `deepseek-v4-pro`、pytest、Ruff。

## Global Constraints

- 输入必须是项目根目录 `data` 下的直接一级子文件夹。
- 一个批次内全部录音只生成一份 `feishu-notes/<批次>笔记.md`。
- 切片音频固定为 MP3、单声道、16 kHz、48 kbps。
- 每片实际文件大小不得超过 `6.5 * 1024 * 1024` 字节，时长不得超过 12 分钟。
- 相邻切片必须重叠 30 秒；最后一片按实际剩余时长生成。
- 超限切片必须缩短后重切，不得上传超限文件。
- 切片写入 `workspace/ASR_truck/<批次>`。
- 逐片转写写入 `workspace/truck_docs/<批次>`。
- 双智能体正式产物写入 `workspace/other/product/<批次>`。
- 修正和审稿记录写入 `workspace/other/review/<批次>`。
- 运行状态和错误写入 `workspace/other/logs/<批次>`。
- 任一切片失败时不得进入双智能体阶段，也不得生成或覆盖最终笔记。
- 只有显式传入 `--confirm-cloud-upload` 才允许调用真实云端接口。
- 不得把 API Key、`data`、`workspace` 或 `feishu-notes` 提交到 Git。

---

### Task 1: 批次路径模型

**Files:**
- Modify: `src/asr_notes/source_job.py`
- Modify: `tests/test_source_job.py`

**Interfaces:**
- Consumes: `source: Path`、项目根目录。
- Produces: 扩展后的 `SourceJob`，新增 `chunk_dir`、`transcript_dir`、`product_dir`、`review_dir` 和 `log_dir`。

- [ ] **Step 1: 写路径映射失败测试**

```python
def test_source_job_derives_classified_workspace_paths(tmp_path: Path) -> None:
    source = tmp_path / "data" / "7.11-7.12"
    source.mkdir(parents=True)
    job = resolve_source_job(source, tmp_path)
    assert job.chunk_dir == tmp_path / "workspace/ASR_truck/7.11-7.12"
    assert job.transcript_dir == tmp_path / "workspace/truck_docs/7.11-7.12"
    assert job.product_dir == tmp_path / "workspace/other/product/7.11-7.12"
    assert job.review_dir == tmp_path / "workspace/other/review/7.11-7.12"
    assert job.log_dir == tmp_path / "workspace/other/logs/7.11-7.12"
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/test_source_job.py::test_source_job_derives_classified_workspace_paths -q`

Expected: FAIL，提示 `SourceJob` 尚无新路径属性。

- [ ] **Step 3: 最小实现路径字段**

扩展 `SourceJob` 数据类并在 `resolve_source_job()` 中按固定映射赋值；保留 `workspace` 作为兼容属性时，将其指向 `product_dir`，不得再创建 `workspace/<批次>`。

- [ ] **Step 4: 验证路径测试**

Run: `python -m pytest tests/test_source_job.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add src/asr_notes/source_job.py tests/test_source_job.py
git commit -m "feat: map classified batch workspaces"
```

### Task 2: 6.5 MiB、30 秒重叠切片

**Files:**
- Create: `src/asr_notes/size_chunks.py`
- Create: `tests/test_size_chunks.py`

**Interfaces:**
- Consumes: `AudioAsset`、输出目录、FFmpeg 执行函数。
- Produces: `ChunkPolicy`、`SizedChunk`、`plan_sized_chunks()`、`extract_sized_chunks()`。

- [ ] **Step 1: 写重叠规划失败测试**

```python
def test_plan_uses_thirty_second_overlap() -> None:
    asset = AudioAsset(id="r-1", path=Path("one.mp3"), sha256="abc", duration_ms=3_000_000)
    policy = ChunkPolicy(target_duration_ms=1_000_000, overlap_ms=30_000)
    chunks = plan_sized_chunks(asset, policy)
    assert [(c.start_ms, c.end_ms) for c in chunks[:3]] == [
        (0, 1_000_000),
        (970_000, 1_970_000),
        (1_940_000, 2_940_000),
    ]
```

- [ ] **Step 2: 运行并确认失败**

Run: `python -m pytest tests/test_size_chunks.py -q`

Expected: FAIL，模块不存在。

- [ ] **Step 3: 实现稳定规划和命名**

`ChunkPolicy` 默认 `max_bytes=6_815_744`、`overlap_ms=30_000`、`bitrate_kbps=48`；目标时长由字节预算估算，`SizedChunk.chunk_id` 固定为 `<recording-id>-cNNNN`。

- [ ] **Step 4: 写实际超限缩短测试**

注入假的提取函数：第一次写出 7 MiB，第二次写出 6 MiB；断言实现缩短结束时间、重切同一片，并只返回合规文件。

- [ ] **Step 5: 实现提取和实测回退**

FFmpeg 参数固定使用 `-vn -ac 1 -ar 16000 -codec:a libmp3lame -b:a 48k`。超限时按 `max_bytes / actual_bytes * 0.97` 缩短时长；每次必须保持 `end_ms > start_ms`，最多重切 5 次，之后明确失败。

- [ ] **Step 6: 验证切片测试**

Run: `python -m pytest tests/test_size_chunks.py tests/test_audio.py -q`

Expected: PASS。

- [ ] **Step 7: 提交**

```powershell
git add src/asr_notes/size_chunks.py tests/test_size_chunks.py
git commit -m "feat: split recordings by encoded size"
```

### Task 3: 逐片转写文档和缓存

**Files:**
- Create: `src/asr_notes/chunk_transcripts.py`
- Create: `tests/test_chunk_transcripts.py`
- Modify: `src/asr_notes/transcribe.py`

**Interfaces:**
- Consumes: `SizedChunk`、`AsrClient`、`RequestBudget`、`SourceJob.transcript_dir`。
- Produces: `ChunkTranscript` 和 `transcribe_sized_chunk()`；每片一份 `<chunk-id>.json`。

- [ ] **Step 1: 写逐片文档测试**

断言 JSON 包含 `batch_name`、`recording_id`、`filename`、`chunk_id`、`start_ms`、`end_ms`、`audio_sha256`、`asr_model`、`strategy_version` 和 `text`。

- [ ] **Step 2: 运行并确认失败**

Run: `python -m pytest tests/test_chunk_transcripts.py -q`

Expected: FAIL，模块不存在。

- [ ] **Step 3: 实现模型和原子写入**

调用 MiMo 前再次检查音频文件大小不超过 6.5 MiB；超限立即抛错，不消耗请求预算。成功响应规范化后写入正式 JSON。

- [ ] **Step 4: 写缓存身份测试**

相同音频哈希、模型和策略重复运行只请求一次；任一身份变化必须重新请求。

- [ ] **Step 5: 实现缓存命中**

正式逐片 JSON 自身携带缓存身份，不再创建混淆用途的额外 raw/meta 文件。

- [ ] **Step 6: 验证逐片转写测试**

Run: `python -m pytest tests/test_chunk_transcripts.py tests/test_transcribe.py tests/test_asr_client.py -q`

Expected: PASS。

- [ ] **Step 7: 提交**

```powershell
git add src/asr_notes/chunk_transcripts.py src/asr_notes/transcribe.py tests/test_chunk_transcripts.py
git commit -m "feat: cache classified chunk transcripts"
```

### Task 4: 重叠文本组合

**Files:**
- Create: `src/asr_notes/transcript_merge.py`
- Create: `tests/test_transcript_merge.py`

**Interfaces:**
- Consumes: 一个录音按时间排序的 `ChunkTranscript`。
- Produces: `MergedTranscript(recording_id, filename, text, review_flags)`。

- [ ] **Step 1: 写可靠重复去除测试**

```python
def test_merge_removes_only_reliable_boundary_duplicate() -> None:
    result = merge_chunk_texts([chunk("今天讨论产品方案，结论如下"), chunk("产品方案，结论如下。下一项是排期")])
    assert result.text.count("产品方案") == 1
```

- [ ] **Step 2: 写不可靠匹配保留测试**

两片边界无可靠共同片段时，断言两侧文本都保留，并出现包含两个切片 ID 的人工复核标记。

- [ ] **Step 3: 运行并确认失败**

Run: `python -m pytest tests/test_transcript_merge.py -q`

Expected: FAIL，模块不存在。

- [ ] **Step 4: 实现保守边界匹配**

只比较前一片尾部和后一片头部；规范化空白后寻找长度至少 12 个中文字符或 30 个英文字符的最长公共边界。达到阈值才删除后一片重复前缀，否则保留并标记。不得在非边界位置删除文本。

- [ ] **Step 5: 验证组合测试**

Run: `python -m pytest tests/test_transcript_merge.py -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```powershell
git add src/asr_notes/transcript_merge.py tests/test_transcript_merge.py
git commit -m "feat: reconcile overlapping transcripts"
```

### Task 5: 双智能体产物目录迁移

**Files:**
- Modify: `src/asr_notes/json_agent.py`
- Modify: `src/asr_notes/two_agent_pipeline.py`
- Modify: `src/asr_notes/note_client.py`
- Modify: `tests/test_json_agent.py`
- Modify: `tests/test_two_agent_pipeline.py`
- Modify: `tests/test_note_client.py`

**Interfaces:**
- Consumes: `SourceJob.product_dir`、`review_dir`、`log_dir` 和 `MergedTranscript`。
- Produces: `product/<批次>/cleaner`、`handoffs`、`writer`，以及相应 `review` 和 `logs` 文件。

- [ ] **Step 1: 写分类目录失败测试**

运行两个假录音的完整假流水线，断言 cleaner、handoffs、outline、sections、final、attempts、reviews 和错误日志只出现在设计规定的目录。

- [ ] **Step 2: 运行并确认失败**

Run: `python -m pytest tests/test_two_agent_pipeline.py -k classified -q`

Expected: FAIL，当前实现仍写入旧 `notes`/`transcripts` 路径。

- [ ] **Step 3: 给智能体客户端注入正式产物和审稿根目录**

`JsonAgent` 的尝试记录写入 `review/<批次>/<role>`；`NoteClient` 的最终审稿写入 `review/<批次>/final`；不得将尝试记录放入 `product`。

- [ ] **Step 4: 迁移 cleaner、handoffs 和 writer 输出**

正式路径固定为 `product/<批次>/cleaner`、`handoffs`、`writer/outline.json`、`writer/sections` 和 `writer/final.json`，并更新缓存身份路径。

- [ ] **Step 5: 验证双智能体测试**

Run: `python -m pytest tests/test_json_agent.py tests/test_note_client.py tests/test_two_agent_pipeline.py -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```powershell
git add src/asr_notes/json_agent.py src/asr_notes/note_client.py src/asr_notes/two_agent_pipeline.py tests/test_json_agent.py tests/test_note_client.py tests/test_two_agent_pipeline.py
git commit -m "feat: classify agent artifacts by purpose"
```

### Task 6: 新流水线编排和失败恢复

**Files:**
- Modify: `src/asr_notes/two_agent_pipeline.py`
- Modify: `tests/test_two_agent_pipeline.py`
- Modify: `src/asr_notes/cli.py`
- Modify: `tests/test_cli.py`

**Interfaces:**
- Consumes: `SourceJob`、`Settings`、切片器、MiMo 和 DeepSeek 客户端。
- Produces: 更新后的 `run_source_pipeline()`。

- [ ] **Step 1: 写批次端到端假客户端测试**

两份原录音各生成多个切片，断言逐片转写按录音组合、cleaner 每录音调用一次、writer 汇总一次，并只返回一个最终 Markdown 路径。

- [ ] **Step 2: 写失败不覆盖测试**

预置旧笔记，让其中一个切片转写失败；断言错误写入 `other/logs/<批次>`，cleaner 和 writer 均未调用，旧笔记内容不变。

- [ ] **Step 3: 运行并确认失败**

Run: `python -m pytest tests/test_two_agent_pipeline.py tests/test_cli.py -q`

Expected: FAIL，新切片编排尚未接入。

- [ ] **Step 4: 实现顺序编排**

固定阶段：清单 → 切片 → 逐片 ASR → 完整性检查 → 重叠组合 → cleaner → handoffs → outline → sections → final/review → 原子 Markdown。每完成一阶段更新 `pipeline-status.json`。

- [ ] **Step 5: 保持 CLI 安全门**

`run --source ... --confirm-cloud-upload` 保持唯一推荐入口；未确认上传时不得创建云端客户端或消耗请求预算。

- [ ] **Step 6: 验证流水线测试**

Run: `python -m pytest tests/test_two_agent_pipeline.py tests/test_cli.py -q`

Expected: PASS。

- [ ] **Step 7: 提交**

```powershell
git add src/asr_notes/two_agent_pipeline.py src/asr_notes/cli.py tests/test_two_agent_pipeline.py tests/test_cli.py
git commit -m "feat: run resumable overlap ASR batches"
```

### Task 7: 文档和全量验证

**Files:**
- Modify: `README.md`
- Modify: `新增录音操作说明.md`
- Modify: `macOS操作说明.md`

**Interfaces:**
- Produces: 与正式 CLI 和目录完全一致的 Windows、macOS 操作说明。

- [ ] **Step 1: 更新目录和切片说明**

三份文档明确 6.5 MiB、30 秒重叠、`ASR_truck`、`truck_docs`、`other/product`、`other/review`、`other/logs` 和最终输出路径。

- [ ] **Step 2: 检查过时路径和密钥**

Run: `rg -n "workspace/<批次>|workspace/audio|audio_chunks|sk-[A-Za-z0-9]{12,}" README.md 新增录音操作说明.md macOS操作说明.md`

Expected: 无推荐流程中的过时路径，无真实密钥。

- [ ] **Step 3: 运行完整验证**

Run: `python -m pytest -q`

Expected: 0 failed。

Run: `python -m ruff check src tests`

Expected: `All checks passed!`

Run: `python -m compileall -q src tests`

Expected: 退出码 0。

Run: `git diff --check`

Expected: 无错误。

- [ ] **Step 4: 提交**

```powershell
git add README.md 新增录音操作说明.md macOS操作说明.md src tests
git commit -m "docs: explain classified overlap ASR workflow"
```

### Task 8: 真实 7.11-7.12 验收

**Files:**
- Runtime input: `data/7.11-7.12/`
- Runtime output: `workspace/ASR_truck/7.11-7.12/`
- Runtime output: `workspace/truck_docs/7.11-7.12/`
- Runtime output: `workspace/other/{product,review,logs}/7.11-7.12/`
- Runtime output: `feishu-notes/7.11-7.12笔记.md`

**Interfaces:**
- Consumes: 5 份真实录音和已配置的云端密钥。
- Produces: 一份真实批次笔记及完整审计产物。

- [ ] **Step 1: 预检环境和录音清单**

Run: `asr-notes doctor`

Expected: `环境检查通过`。

Run: `asr-notes inventory --source "data/7.11-7.12"`

Expected: 发现 5 个唯一录音。

- [ ] **Step 2: 执行真实流水线**

Run: `asr-notes run --source "data/7.11-7.12" --confirm-cloud-upload`

Expected: 输出 `feishu-notes/7.11-7.12笔记.md`。

- [ ] **Step 3: 自动检查产物**

确认每片不超过 6.5 MiB、每片都有转写 JSON、错误数组为空、正式产物和审稿目录完整、最终 Markdown 存在且非空。

- [ ] **Step 4: 人工抽查边界和笔记**

抽查每份录音开头、中间、结尾及至少两个重叠边界；检查最终笔记覆盖 5 份录音，包含摘要、主题章节、思维导图、内容表格、证据来源和人工复核提示。

- [ ] **Step 5: 最终 Git 检查**

Run: `git status --short`

Expected: 运行时目录均被忽略，工作树干净。
