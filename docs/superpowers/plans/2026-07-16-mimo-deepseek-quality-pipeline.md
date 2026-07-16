# MiMo、DeepSeek 与笔记质量流水线实施计划

> **面向智能体执行者：** 必须使用 `executing-plans` 在当前任务内逐项实施；每项严格执行测试先行、先红后绿，并在任务边界提交。

**目标：** 将现有 OpenAI 单供应商流水线改造成 MiMo `mimo-v2.5-asr` 录音识别、DeepSeek `deepseek-v4-pro` 分层笔记生成，并增加确定性校验、修正智能体、最终审稿智能体、思维导图和动态表格。

**架构：** 配置层为 MiMo 与 DeepSeek 分别保存密钥、Base URL 和模型；MiMo 客户端通过 Chat Completions 发送 Base64 音频，并用本地音频块边界建立证据时间范围。DeepSeek 客户端使用 JSON Output 生成 Pydantic 数据，质量层负责确定性校验、最多两次修正和一次最终审稿；渲染层只把已校验的树和表格转换成 Mermaid、缩进树与飞书风格 Markdown。

**技术栈：** Python 3.11+、OpenAI Python SDK 1.x/2.x、Pydantic 2、Typer、pytest、Ruff、python-dotenv、ffmpeg/ffprobe。

## 全局约束

- MiMo 密钥只能从 `MIMO_API_KEY` 读取，DeepSeek 密钥只能从 `DEEPSEEK_API_KEY` 读取，严禁写入源码、测试、文档、日志或 Git。
- ASR 默认模型必须是 `mimo-v2.5-asr`，Base URL 必须默认为 `https://api.xiaomimimo.com/v1`，语言必须为 `auto`。
- 笔记默认模型必须是 `deepseek-v4-pro`，Base URL 必须默认为 `https://api.deepseek.com`，使用 JSON Output、思考模式和 `reasoning_effort=high`。
- 音频默认切块时长为 5 分钟；MiMo 未提供的逐句时间戳、置信度和说话人标签不得伪造，内部统一使用块级时间范围和 `speaker_id=UNKNOWN`。
- 原始 MiMo 响应不可覆盖；修改提示词、模型或供应商后不得复用旧笔记缓存。
- 每次 DeepSeek 输出必须先经过确定性校验；失败时最多修正两次，仍失败就停止该分支并保留尝试记录。
- 最终笔记必须额外经过一次独立审稿；修正后的结果仍须重新通过确定性校验。
- 思维导图和表格由 DeepSeek 输出结构化数据，本地代码负责 Mermaid、缩进树和 Markdown 表格渲染。
- 最终文档参考指定飞书文档：一级标题后依次为时间/主题说明、`📌` 核心摘要；主章节使用中文数字、子章节使用阿拉伯数字；关键结论使用 `❗` 提示块，关键词加粗。
- 图表必须来自录音内容，不得为丰富排版而虚构关系；Mermaid 无法渲染时必须保留可读的缩进树。
- 所有行为变更必须先写失败测试并确认按预期失败，再写最小实现。

---

## 文件结构

- 修改 `src/asr_notes/config.py`：拆分供应商配置和密钥。
- 修改 `src/asr_notes/cli.py`：分别检查 MiMo 与 DeepSeek 密钥，修正文案。
- 修改 `src/asr_notes/asr_client.py`：实现 MiMo Chat Completions 音频请求。
- 修改 `src/asr_notes/transcribe.py`：把纯文本响应转换为块级证据片段。
- 修改 `src/asr_notes/models.py`：增加思维导图、表格和审稿数据契约。
- 新建 `src/asr_notes/quality.py`：确定性校验和证据索引。
- 修改 `src/asr_notes/note_client.py`：实现 DeepSeek JSON Output、修正和审稿角色。
- 修改 `src/asr_notes/summarize.py`：缓存加入供应商、模型和提示词版本。
- 修改 `src/asr_notes/pipeline.py`：向两个阶段注入独立配置并传递块时长。
- 修改 `src/asr_notes/render.py`：渲染飞书层级、Mermaid、缩进树和表格。
- 新建 `.env.example`：只保存变量名和非敏感默认值。
- 修改 `README.md`：记录双供应商配置、质量门和运行流程。
- 修改相应 `tests/test_*.py`：覆盖所有新增行为。

---

### 任务 1：拆分 MiMo 与 DeepSeek 配置

**文件：**

- 修改：`src/asr_notes/config.py`
- 修改：`src/asr_notes/cli.py`
- 修改：`src/asr_notes/pipeline.py`
- 修改：`tests/test_config.py`
- 修改：`tests/test_cli.py`
- 修改：`tests/test_pipeline.py`
- 新建：`.env.example`

**接口：**

- 产出：`Settings.mimo_api_key`、`Settings.deepseek_api_key`、`Settings.asr_base_url`、`Settings.note_base_url`、`Settings.asr_model`、`Settings.note_model`。
- 默认值：MiMo URL `https://api.xiaomimimo.com/v1`、DeepSeek URL `https://api.deepseek.com`、ASR 模型 `mimo-v2.5-asr`、笔记模型 `deepseek-v4-pro`、切块 5 分钟。

- [ ] **步骤 1：写配置失败测试**

```python
def test_settings_loads_separate_provider_credentials(monkeypatch, tmp_path):
    monkeypatch.setenv("MIMO_API_KEY", "mimo-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test")
    settings = Settings.load(tmp_path, load_env=False)
    assert settings.mimo_api_key == "mimo-test"
    assert settings.deepseek_api_key == "deepseek-test"
    assert settings.asr_model == "mimo-v2.5-asr"
    assert settings.note_model == "deepseek-v4-pro"
    assert settings.max_audio_chunk_minutes == 5
```

再增加两个单独缺少 `MIMO_API_KEY`、`DEEPSEEK_API_KEY` 的测试，分别断言明确错误消息。

- [ ] **步骤 2：运行测试并确认失败**

运行：`python -m pytest tests/test_config.py tests/test_cli.py tests/test_pipeline.py -q`

预期：因 `Settings` 尚无双密钥字段、默认模型仍为 OpenAI 而失败。

- [ ] **步骤 3：实现最小配置拆分**

`Settings` 使用以下字段：

```python
@dataclass(frozen=True)
class Settings:
    workspace: Path
    mimo_api_key: str
    deepseek_api_key: str
    asr_base_url: str
    note_base_url: str
    asr_model: str
    note_model: str
    max_audio_chunk_minutes: int
    max_api_requests: int
```

`doctor` 同时检查两个变量；`transcribe` 只需要 MiMo 配置，`summarize` 只需要 DeepSeek 配置，但 `Settings.load()` 对完整流水线要求两者均存在。`.env.example` 仅包含占位值：

```dotenv
MIMO_API_KEY=
DEEPSEEK_API_KEY=
MIMO_BASE_URL=https://api.xiaomimimo.com/v1
DEEPSEEK_BASE_URL=https://api.deepseek.com
ASR_MODEL=mimo-v2.5-asr
NOTE_MODEL=deepseek-v4-pro
MAX_AUDIO_CHUNK_MINUTES=5
MAX_API_REQUESTS=150
```

- [ ] **步骤 4：运行任务测试并确认通过**

运行：`python -m pytest tests/test_config.py tests/test_cli.py tests/test_pipeline.py -q`

预期：全部通过。

- [ ] **步骤 5：提交配置任务**

```powershell
git add .env.example src/asr_notes/config.py src/asr_notes/cli.py src/asr_notes/pipeline.py tests/test_config.py tests/test_cli.py tests/test_pipeline.py
git commit -m "feat: split MiMo and DeepSeek configuration"
```

---

### 任务 2：实现 MiMo ASR 适配器和块级证据

**文件：**

- 修改：`src/asr_notes/asr_client.py`
- 修改：`src/asr_notes/transcribe.py`
- 修改：`src/asr_notes/pipeline.py`
- 修改：`tests/test_asr_client.py`
- 修改：`tests/test_transcribe.py`
- 修改：`tests/test_pipeline.py`

**接口：**

- `AsrClient(api_key: str, model: str, base_url: str, ...)`。
- `AsrClient.transcribe(path: Path) -> dict[str, Any]` 返回完整 Chat Completion JSON。
- `normalize_response(..., raw: dict[str, Any], duration_ms: int) -> list[TranscriptSegment]`。

- [ ] **步骤 1：写 MiMo 请求失败测试**

测试构造假 `sdk.chat.completions.create`，写入一个小型 WAV 路径并断言：

```python
call = calls[0]
assert call["model"] == "mimo-v2.5-asr"
assert call["extra_body"] == {"asr_options": {"language": "auto"}}
audio = call["messages"][0]["content"][0]
assert audio["type"] == "input_audio"
assert audio["input_audio"]["data"].startswith("data:audio/wav;base64,")
```

同时断言默认 SDK 由 `OpenAI(api_key=..., base_url=...)` 创建，并保留现有 429/5xx 指数退避测试。

- [ ] **步骤 2：运行 ASR 测试并确认失败**

运行：`python -m pytest tests/test_asr_client.py tests/test_transcribe.py tests/test_pipeline.py -q`

预期：现有实现调用 `audio.transcriptions.create`，测试失败。

- [ ] **步骤 3：实现 MiMo 请求**

读取音频字节，使用 `base64.b64encode` 和 `mimetypes.guess_type` 构造 Data URL；调用：

```python
response = self.sdk.chat.completions.create(
    model=self.model,
    messages=[{
        "role": "user",
        "content": [{
            "type": "input_audio",
            "input_audio": {"data": data_url},
        }],
    }],
    extra_body={"asr_options": {"language": "auto"}},
)
return response.model_dump(mode="json")
```

空 `choices`、空 `message.content` 或非字符串内容抛出 `ValueError("MiMo ASR returned no transcript text")`。

- [ ] **步骤 4：实现块级规范化并测试**

`normalize_response` 从 `raw["choices"][0]["message"]["content"]` 取文本，生成一个片段：起点为 `offset_ms`，终点为 `offset_ms + duration_ms`，说话人为 `UNKNOWN`，置信度为 `None`。`pipeline.transcribe_stage` 传入 `chunk.end_ms - chunk.start_ms`。

运行：`python -m pytest tests/test_asr_client.py tests/test_transcribe.py tests/test_pipeline.py -q`

预期：全部通过，缓存的原始文件仍保存完整响应。

- [ ] **步骤 5：提交 MiMo 任务**

```powershell
git add src/asr_notes/asr_client.py src/asr_notes/transcribe.py src/asr_notes/pipeline.py tests/test_asr_client.py tests/test_transcribe.py tests/test_pipeline.py
git commit -m "feat: transcribe audio with MiMo ASR"
```

---

### 任务 3：增加思维导图、表格和确定性质量校验

**文件：**

- 修改：`src/asr_notes/models.py`
- 新建：`src/asr_notes/quality.py`
- 新建：`tests/test_quality.py`
- 修改：`tests/test_render.py`
- 修改：`tests/test_summarize.py`

**接口：**

- `MindMapNode(id, label, parent_id, evidence)` 使用扁平父子关系。
- `NoteTableRow(cells, evidence)`、`NoteTable(title, headers, rows)`。
- `ReviewResult(issues)`。
- `validate_structured_note(note, payload, *, require_visuals) -> list[str]`。

- [ ] **步骤 1：写数据契约和质量失败测试**

至少覆盖：重复节点 ID、缺失父节点、环、表格行列数不一致、未知证据 ID、事实无证据，以及最终笔记缺少思维导图或表格。

```python
errors = validate_structured_note(note, payload, require_visuals=True)
assert "final note requires a mind map" in errors
assert "final note requires at least one table" in errors
```

- [ ] **步骤 2：运行质量测试并确认失败**

运行：`python -m pytest tests/test_quality.py tests/test_render.py tests/test_summarize.py -q`

预期：模型和 `quality` 模块尚不存在，测试收集或断言失败。

- [ ] **步骤 3：实现数据模型**

```python
class MindMapNode(BaseModel):
    id: str
    label: str
    parent_id: str | None = None
    evidence: list[EvidenceRef] = Field(default_factory=list)

class NoteTableRow(BaseModel):
    cells: list[str]
    evidence: list[EvidenceRef] = Field(default_factory=list)

class NoteTable(BaseModel):
    title: str
    headers: list[str]
    rows: list[NoteTableRow]

class ReviewResult(BaseModel):
    issues: list[str]
```

`StructuredNote` 增加带默认空列表的 `mind_map` 与 `tables`，保持旧缓存可读取。

- [ ] **步骤 4：实现确定性校验**

从 payload 递归收集所有 `segment_id/start_ms/end_ms` 形成证据索引；验证引用 ID 与时间范围完全匹配。思维导图必须唯一根、父节点存在且无环；每个表格至少一个表头，所有行的 `cells` 数量等于表头数。

- [ ] **步骤 5：运行质量测试并确认通过**

运行：`python -m pytest tests/test_quality.py tests/test_render.py tests/test_summarize.py -q`

预期：全部通过。

- [ ] **步骤 6：提交质量模型任务**

```powershell
git add src/asr_notes/models.py src/asr_notes/quality.py tests/test_quality.py tests/test_render.py tests/test_summarize.py
git commit -m "feat: validate note visuals and evidence"
```

---

### 任务 4：实现 DeepSeek JSON 生成、修正智能体和最终审稿

**文件：**

- 修改：`src/asr_notes/note_client.py`
- 修改：`src/asr_notes/pipeline.py`
- 修改：`tests/test_note_client.py`
- 修改：`tests/test_pipeline.py`

**接口：**

- `NoteClient(api_key, model, base_url, workspace, budget, ...)`。
- `NoteClient.cache_identity -> dict[str, str]`。
- `NoteClient.create_note(stage, payload) -> StructuredNote` 内部完成生成、校验、修正和最终审稿。

- [ ] **步骤 1：写 DeepSeek 请求失败测试**

假 SDK 捕获 `chat.completions.create`，断言：

```python
assert call["model"] == "deepseek-v4-pro"
assert call["response_format"] == {"type": "json_object"}
assert call["reasoning_effort"] == "high"
assert call["extra_body"] == {"thinking": {"type": "enabled"}}
assert "JSON" in call["messages"][0]["content"]
```

返回内容使用 `StructuredNote.model_dump_json()`，客户端用 `StructuredNote.model_validate_json()` 解析。

- [ ] **步骤 2：写修正循环和审稿失败测试**

覆盖以下序列：初稿证据无效 → 第一次修正仍失败 → 第二次修正通过；第三次不得调用。另测最终阶段初稿通过 → 审稿返回问题 → 受约束修正 → 再校验通过。断言 `notes/attempts` 与 `notes/reviews` 产生不含密钥的 JSON 文件。

- [ ] **步骤 3：运行客户端测试并确认失败**

运行：`python -m pytest tests/test_note_client.py tests/test_pipeline.py -q`

预期：当前实现使用 OpenAI Responses API，相关断言失败。

- [ ] **步骤 4：实现 DeepSeek 生成请求**

创建 `OpenAI(api_key=api_key, base_url=base_url)`，系统提示包含中文规则、JSON 字样、`StructuredNote.model_json_schema()` 和一份最小合法 JSON 示例。调用 Chat Completions；空内容、JSON 解析失败和 Pydantic 失败都转换为可记录的质量错误。

- [ ] **步骤 5：实现修正和审稿状态机**

生成后调用 `validate_structured_note`。失败时把原输出、错误清单、原 payload 和合法证据索引交给修正角色，最多两次。`stage == "final"` 时调用审稿角色输出 `ReviewResult`；有问题则只允许一次审稿后修正。所有修正结果重新运行确定性校验，调用次数均消耗共享 `RequestBudget`。

每次尝试的文件名包含阶段、输入哈希、角色和序号；内容只包含模型、prompt 版本、输出和错误，不包含任何 API Key。

- [ ] **步骤 6：运行客户端和流水线测试并确认通过**

运行：`python -m pytest tests/test_note_client.py tests/test_pipeline.py -q`

预期：全部通过。

- [ ] **步骤 7：提交 DeepSeek 智能体任务**

```powershell
git add src/asr_notes/note_client.py src/asr_notes/pipeline.py tests/test_note_client.py tests/test_pipeline.py
git commit -m "feat: generate and repair notes with DeepSeek"
```

---

### 任务 5：把供应商和提示词版本纳入缓存指纹

**文件：**

- 修改：`src/asr_notes/summarize.py`
- 修改：`tests/test_summarize.py`

**接口：**

- `_cache_payload(stage, payload, client) -> dict[str, object]`。
- 缓存 JSON 保存 `input_hash`、`stage` 和 `client_identity`。

- [ ] **步骤 1：写缓存失效失败测试**

使用两个 `cache_identity` 不同的假客户端对同一输入运行层级摘要，断言第二次重新调用；身份相同则继续命中缓存。

- [ ] **步骤 2：运行缓存测试并确认失败**

运行：`python -m pytest tests/test_summarize.py -q`

预期：现有缓存只哈希 payload，切换模型后错误命中。

- [ ] **步骤 3：实现缓存身份**

哈希以下规范化对象：

```python
{
    "stage": stage,
    "payload": payload,
    "client_identity": client.cache_identity,
}
```

`NoteClient.cache_identity` 至少包含 `provider=deepseek`、模型、Base URL 和三个提示词版本；不得包含密钥。

- [ ] **步骤 4：运行缓存测试并确认通过**

运行：`python -m pytest tests/test_summarize.py -q`

预期：全部通过。

- [ ] **步骤 5：提交缓存任务**

```powershell
git add src/asr_notes/summarize.py tests/test_summarize.py
git commit -m "fix: invalidate notes when model prompts change"
```

---

### 任务 6：渲染飞书风格思维导图和表格

**文件：**

- 修改：`src/asr_notes/render.py`
- 修改：`tests/test_render.py`

**接口：**

- `render_mind_map(nodes: list[MindMapNode]) -> str`。
- `render_mind_map_fallback(nodes: list[MindMapNode]) -> str`。
- `render_table(table: NoteTable) -> str`。
- `render_markdown(note: StructuredNote) -> str`。

- [ ] **步骤 1：写渲染失败测试**

固定一棵三层树和一张两列表格，断言输出包含：一级标题、`📌`、中文数字章节、`mindmap` Mermaid 代码块、缩进树降级内容、转义后的 Markdown 表格和 `❗` 审核提示。

- [ ] **步骤 2：运行渲染测试并确认失败**

运行：`python -m pytest tests/test_render.py -q`

预期：当前渲染器没有思维导图和动态表格，断言失败。

- [ ] **步骤 3：实现安全渲染**

Mermaid 节点 ID 只使用结构化 `id` 的字母数字下划线归一化结果，标签中的双引号和换行转义；Markdown 单元格转义 `|` 和换行。缩进树按父子关系稳定排序，确保即使飞书不支持 Mermaid 仍可阅读。

章节顺序为：标题与主题说明 → `📌` 核心摘要 → 一、思维导图 → 二、核心主题与内容表格 → 三、关键事实/决策/行动项 → 四、分歧与未决问题 → 五、审核提示与证据索引。空章节不输出。

- [ ] **步骤 4：运行渲染测试并确认通过**

运行：`python -m pytest tests/test_render.py -q`

预期：全部通过。

- [ ] **步骤 5：提交渲染任务**

```powershell
git add src/asr_notes/render.py tests/test_render.py
git commit -m "feat: render Feishu mind maps and tables"
```

---

### 任务 7：更新文档并完成全量验证

**文件：**

- 修改：`README.md`
- 修改：`docs/superpowers/plans/2026-07-16-cloud-asr-feishu-notes.md`

**接口：** 无新增运行时接口。

- [ ] **步骤 1：更新用户文档**

README 必须说明：安装方式、`.env.example` 复制方式、两个密钥的职责、默认模型、5 分钟切块、MiMo 仅有块级证据、修正/审稿调用可能增加费用、样本运行命令和最终文件路径。旧计划中的全局模型约束改为 MiMo 与 DeepSeek 当前默认值，不写入真实密钥。

- [ ] **步骤 2：运行全量单元测试**

运行：`python -m pytest -q`

预期：全部通过，无跳过和失败。

- [ ] **步骤 3：运行静态检查**

运行：`python -m ruff check src tests`

预期：`All checks passed!`

- [ ] **步骤 4：运行编译和 CLI 冒烟检查**

运行：

```powershell
python -m compileall -q src tests
asr-notes --help
```

预期：退出码均为 0，帮助中包含 `doctor`、`inventory`、`transcribe`、`summarize`、`render` 和 `run`。

- [ ] **步骤 5：检查安全和工作区**

运行：

```powershell
git diff --check
git status --short
rg -n "sk-[A-Za-z0-9]" . -g '!\.env' -g '!workspace/**' -g '!.git/**'
```

预期：差异无空白错误；只有本任务预期文件；源码、测试、文档中没有真实密钥形态。

- [ ] **步骤 6：提交文档与验收任务**

```powershell
git add README.md docs/superpowers/plans/2026-07-16-cloud-asr-feishu-notes.md
git commit -m "docs: document MiMo and DeepSeek workflow"
```

---

## 最终人工样本验收

代码验证通过后，把已轮换的新密钥写入本地 `.env`，准备一段允许上传的 5 至 20 分钟代表性录音，然后执行：

```powershell
asr-notes doctor
asr-notes run --sample-minutes 20 --confirm-cloud-upload
```

验收 `workspace/notes/final/feishu-notes.md` 是否满足：转写没有明显截断；每个关键事实能够回查到 5 分钟音频块；思维导图层级忠于内容；表格列与内容匹配；最终审稿问题已经修正或进入人工复核。没有代表性录音、有效余额或用户确认时，不自动发起付费请求。
