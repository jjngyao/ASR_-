# Reference-Style Chapter Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将现有整批笔记生成改造成“课程规划、分章写作、全文编辑、独立审稿”流水线，并为同一批次输出不覆盖旧文件的递增副本笔记。

**Architecture:** ASR 与清洗阶段保持不变；新增独立的课程蓝图、章节草稿和编辑后全文模型，由专用 DeepSeek 客户端逐阶段调用。流水线按章节缓存和返工，最后使用参考文档风格渲染器生成 Markdown，并由评分审稿器执行章节级与全文级验收。

**Tech Stack:** Python 3.11+、Pydantic v2、OpenAI Python SDK（DeepSeek OpenAI-compatible API）、Typer、pytest、Ruff、Mermaid Markdown。

## Global Constraints

- 继续使用 `deepseek-v4-pro`，不更换笔记模型。
- 不重新转写已经成功缓存的录音；新副本默认复用 ASR 与清洗缓存。
- 录音内容为主体；外部通用知识只能放入明确标记的 `💡 拓展知识`。
- 最终文档不得展示录音 ID、分段 ID、时间戳、证据链接或原始转写索引。
- 图表按内容需要生成，禁止每节强制配图，禁止 Mermaid `mindmap` 和覆盖全文的复杂总览图。
- 现有笔记不得覆盖；同批次依次输出 `<批次>1笔记.md`、`<批次>2笔记.md`、`<批次>3笔记.md`。
- 中间产物分别存入 `product/<批次>/planner`、`chapters`、`editor`，审稿记录存入 `review/<批次>/chapters` 与 `final`。
- 章节审稿低于 80 分时仅返工该章；关键问题未解决时不得输出最终 Markdown。

---

### Task 1: 递增副本输出路径

**Files:**
- Modify: `src/asr_notes/source_job.py`
- Test: `tests/test_source_job.py`

**Interfaces:**
- Consumes: `build_source_job(source: Path, root: Path) -> SourceJob`
- Produces: `next_note_output_path(notes_dir: Path, batch_name: str) -> Path`

- [ ] **Step 1: 写失败测试**

```python
def test_source_job_uses_next_copy_without_overwriting(tmp_path: Path) -> None:
    source = tmp_path / "data" / "7.11-7.12-副本"
    source.mkdir(parents=True)
    notes = tmp_path / "feishu-notes"
    notes.mkdir()
    (notes / "7.11-7.12-副本笔记.md").write_text("旧", encoding="utf-8")
    (notes / "7.11-7.12-副本1笔记.md").write_text("旧1", encoding="utf-8")

    job = build_source_job(source, tmp_path)

    assert job.output_path == notes / "7.11-7.12-副本2笔记.md"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_source_job.py::test_source_job_uses_next_copy_without_overwriting -q`

Expected: FAIL，当前路径仍为 `7.11-7.12-副本笔记.md`。

- [ ] **Step 3: 实现最小路径选择函数**

```python
def next_note_output_path(notes_dir: Path, batch_name: str) -> Path:
    base = notes_dir / f"{batch_name}笔记.md"
    if not base.exists():
        return base
    index = 1
    while (candidate := notes_dir / f"{batch_name}{index}笔记.md").exists():
        index += 1
    return candidate
```

在 `build_source_job` 中使用该函数，不改动批次工作区名称。

- [ ] **Step 4: 运行路径测试**

Run: `python -m pytest tests/test_source_job.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add src/asr_notes/source_job.py tests/test_source_job.py
git commit -m "feat: preserve prior batch notes with numbered copies"
```

### Task 2: 课程蓝图、章节与评分数据模型

**Files:**
- Create: `src/asr_notes/course_models.py`
- Create: `tests/test_course_models.py`

**Interfaces:**
- Produces: `CourseBlueprint`、`CoursePart`、`ChapterPlan`、`ChapterDraft`、`CourseDocument`、`ContentBlock`、`ScoredReview`
- Later tasks serialize these Pydantic models with `model_dump(mode="json")`.

- [ ] **Step 1: 写数据模型失败测试**

```python
def test_chapter_draft_allows_selective_visuals_and_marked_extensions() -> None:
    draft = ChapterDraft(
        chapter_id="c01",
        title="绝对评分法：按照统一标准评价单个回答",
        intro="本章解释绝对评分法。",
        blocks=[
            ContentBlock(kind="definition", title="什么是绝对评分法", body=["按标准评分。"]),
            ContentBlock(kind="extension", title="💡 拓展知识", body=["评分量表需校准。"]),
        ],
        source_section_ids=["s0001"],
    )
    assert draft.mermaid is None
    assert draft.blocks[1].kind == "extension"


def test_scored_review_requires_score_between_zero_and_one_hundred() -> None:
    with pytest.raises(ValidationError):
        ScoredReview(score=101, critical_issues=[], revision_requests=[])
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_course_models.py -q`

Expected: FAIL with `ModuleNotFoundError: asr_notes.course_models`。

- [ ] **Step 3: 实现模型**

```python
BlockKind = Literal[
    "definition", "principle", "steps", "example", "extension",
    "table", "callout", "summary", "checklist", "quiz",
]


class ContentBlock(BaseModel):
    kind: BlockKind
    title: str
    body: list[str] = Field(default_factory=list)
    table: NoteTable | None = None


class ChapterPlan(BaseModel):
    chapter_id: str
    part_id: str
    title: str
    learning_goal: str
    source_section_ids: list[str]
    required_topics: list[str]
    suggested_blocks: list[BlockKind]
    visual_type: Literal["flowchart", "sequence", "relationship"] | None = None


class CoursePart(BaseModel):
    part_id: str
    title: str
    goal: str
    chapter_ids: list[str]


class CourseBlueprint(BaseModel):
    title: str
    audience: str
    parts: list[CoursePart]
    chapters: list[ChapterPlan]
    glossary_terms: list[str]
    comparison_topics: list[str]


class ChapterDraft(BaseModel):
    chapter_id: str
    title: str
    intro: str
    blocks: list[ContentBlock]
    mermaid: str | None = None
    source_section_ids: list[str]


class CourseDocument(BaseModel):
    title: str
    audience: str
    parts: list[CoursePart]
    chapters: list[ChapterDraft]
    glossary: NoteTable
    comparisons: list[ContentBlock]
    review_checklist: list[str]
    quiz: list[str]
    practice_actions: list[str]


class ScoredReview(BaseModel):
    score: int = Field(ge=0, le=100)
    critical_issues: list[str]
    revision_requests: list[str]
```

- [ ] **Step 4: 运行模型测试**

Run: `python -m pytest tests/test_course_models.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add src/asr_notes/course_models.py tests/test_course_models.py
git commit -m "feat: define course planning and chapter models"
```

### Task 3: 参考风格多阶段 DeepSeek 客户端

**Files:**
- Create: `src/asr_notes/course_client.py`
- Create: `tests/test_course_client.py`

**Interfaces:**
- Consumes: cleaned payload sections and Task 2 models.
- Produces:
  - `plan_course(payload: dict) -> CourseBlueprint`
  - `write_chapter(plan: ChapterPlan, source_payload: dict) -> ChapterDraft`
  - `review_chapter(plan: ChapterPlan, draft: ChapterDraft) -> ScoredReview`
  - `revise_chapter(plan: ChapterPlan, draft: ChapterDraft, review: ScoredReview) -> ChapterDraft`
  - `edit_course(blueprint: CourseBlueprint, chapters: list[ChapterDraft]) -> CourseDocument`
  - `review_course(document: CourseDocument) -> ScoredReview`

- [ ] **Step 1: 写失败测试，验证提示词边界与阶段职责**

```python
def test_course_client_prompts_reference_style_and_marks_extensions(tmp_path: Path) -> None:
    client, completions = make_client(tmp_path, [blueprint_json()])
    client.plan_course(source_payload())
    prompt = completions.calls[0]["messages"][0]["content"]
    assert "概念原理到项目实操" in prompt
    assert "💡 拓展知识" in prompt
    assert "不得强制每章配图" in prompt
    assert "术语速查" in prompt
    assert "复盘清单" in prompt
    assert "自测题" in prompt
```

再增加测试，确认章节审稿提示词包含 100 分量表、80 分阈值、参考文档写法相似度和关键问题。

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_course_client.py -q`

Expected: FAIL with `ModuleNotFoundError: asr_notes.course_client`。

- [ ] **Step 3: 实现基于 Schema 的阶段调用和缓存**

```python
class CourseClient:
    def plan_course(self, payload: dict[str, object]) -> CourseBlueprint:
        return self._call("planner-v1", PLANNER_RULES, payload, CourseBlueprint)

    def write_chapter(
        self, plan: ChapterPlan, source_payload: dict[str, object]
    ) -> ChapterDraft:
        return self._call(
            "chapter-writer-v1",
            CHAPTER_RULES,
            {"plan": plan.model_dump(mode="json"), "source": source_payload},
            ChapterDraft,
        )
```

`_call` 使用 JSON Schema、`reasoning_effort="high"`、原子写入缓存及至多两次结构修复。阶段提示词必须分别限制职责，禁止规划器提前写正文，禁止章节写作者读取无关章节。

- [ ] **Step 4: 运行客户端测试**

Run: `python -m pytest tests/test_course_client.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add src/asr_notes/course_client.py tests/test_course_client.py
git commit -m "feat: add reference-style course generation client"
```

### Task 4: 覆盖校验、选择性图表与章节返工

**Files:**
- Create: `src/asr_notes/course_quality.py`
- Create: `tests/test_course_quality.py`

**Interfaces:**
- Consumes: Task 2 models.
- Produces:
  - `validate_blueprint(blueprint, source_section_ids) -> list[str]`
  - `validate_chapter(plan, draft) -> list[str]`
  - `chapter_passes(review: ScoredReview) -> bool`

- [ ] **Step 1: 写失败测试**

```python
def test_blueprint_must_cover_every_source_section() -> None:
    errors = validate_blueprint(blueprint_covering(["s0001"]), {"s0001", "s0002"})
    assert errors == ["course blueprint does not cover input section: s0002"]


def test_chapter_can_omit_mermaid_but_rejects_mindmap() -> None:
    assert validate_chapter(plan(), draft(mermaid=None)) == []
    assert "mindmap is forbidden" in validate_chapter(plan(), draft(mermaid="mindmap\n root((x))"))


def test_review_fails_below_eighty_or_with_critical_issue() -> None:
    assert not chapter_passes(ScoredReview(score=79, critical_issues=[], revision_requests=[]))
    assert not chapter_passes(ScoredReview(score=90, critical_issues=["曲解原意"], revision_requests=[]))
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_course_quality.py -q`

Expected: FAIL with missing functions。

- [ ] **Step 3: 实现确定性校验**

校验必须覆盖：全部输入章节、章节来源合法性、拓展块标题、Mermaid 类型、禁止可见证据索引、章节 ID 一致性、80 分阈值和关键问题为空。

```python
def chapter_passes(review: ScoredReview) -> bool:
    return review.score >= 80 and not review.critical_issues
```

- [ ] **Step 4: 运行质量测试**

Run: `python -m pytest tests/test_course_quality.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add src/asr_notes/course_quality.py tests/test_course_quality.py
git commit -m "feat: validate course coverage and scored reviews"
```

### Task 5: 参考风格 Markdown 渲染器

**Files:**
- Create: `src/asr_notes/course_render.py`
- Create: `tests/test_course_render.py`

**Interfaces:**
- Consumes: edited `CourseDocument` from Task 3.
- Produces: `render_course_markdown(document: CourseDocument) -> str`

- [ ] **Step 1: 写失败测试**

```python
def test_render_course_uses_parts_callouts_tables_and_selective_diagrams() -> None:
    output = render_course_markdown(sample_course_document())
    assert "## Part 1 · 评测基础" in output
    assert "### 一、绝对评分法：按照统一标准评价单个回答" in output
    assert "> 📌 **要点总结**" in output
    assert "> 💡 **拓展知识**" in output
    assert "| 方法 | 判断方式 | 适用场景 |" in output
    assert "```mermaid" in output
    assert "mindmap" not in output
    assert "录音 ID" not in output


def test_render_course_does_not_add_diagram_to_text_only_chapter() -> None:
    output = render_course_markdown(document_with_text_only_chapter())
    assert output.count("```mermaid") == 0
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_course_render.py -q`

Expected: FAIL with missing module。

- [ ] **Step 3: 实现按块渲染**

渲染器只负责确定性格式转换：分区、中文章节编号、正文块、表格、提示框、可选 Mermaid、术语速查、复盘清单和自测题。复用 `render_table` 与现有证据索引清理函数，不自行决定内容。

- [ ] **Step 4: 运行渲染测试**

Run: `python -m pytest tests/test_course_render.py tests/test_render.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add src/asr_notes/course_render.py tests/test_course_render.py
git commit -m "feat: render reference-style course notes"
```

### Task 6: 将多阶段生成接入批次流水线

**Files:**
- Modify: `src/asr_notes/two_agent_pipeline.py`
- Modify: `src/asr_notes/config.py`
- Modify: `tests/test_two_agent_pipeline.py`
- Modify: `tests/test_config.py`

**Interfaces:**
- Consumes: Task 1 output path、Task 3 `CourseClient`、Task 4 validators、Task 5 renderer.
- Produces: `run_course_generation(payload, client, job) -> CourseDocument`

- [ ] **Step 1: 写失败的端到端单元测试**

测试替身记录调用顺序并返回两章蓝图：

```python
output = run_source_pipeline(job, settings, clients=clients)

assert course_client.calls == [
    "plan", "write:c01", "review:c01", "revise:c01", "review:c01",
    "write:c02", "review:c02", "edit", "review:final",
]
assert output.name == "7.11-7.12-副本1笔记.md"
assert (job.product_dir / "planner" / "blueprint.json").exists()
assert (job.product_dir / "chapters" / "c01.json").exists()
assert (job.product_dir / "editor" / "final.json").exists()
assert (job.review_dir / "chapters" / "c01-review-0.json").exists()
```

另写失败测试确认旧笔记不变、单章失败不写最终文档、缓存命中时不调用 ASR 和清洗。

- [ ] **Step 2: 运行流水线测试确认失败**

Run: `python -m pytest tests/test_two_agent_pipeline.py tests/test_config.py -q`

Expected: FAIL，当前仍调用单次 final writer。

- [ ] **Step 3: 实现多阶段编排**

```python
blueprint = course_client.plan_course(payload)
ensure_valid_blueprint(blueprint, source_section_ids)
chapters = []
for plan in blueprint.chapters:
    draft = course_client.write_chapter(plan, select_sources(payload, plan))
    for attempt in range(3):
        review = course_client.review_chapter(plan, draft)
        save_chapter_review(job, plan.chapter_id, attempt, review)
        if chapter_passes(review):
            break
        draft = course_client.revise_chapter(plan, draft, review)
    else:
        raise RuntimeError(f"chapter review failed: {plan.chapter_id}")
    chapters.append(draft)
document = course_client.edit_course(blueprint, chapters)
```

全文审稿采用相同的“评分通过或定向修正”策略。成功后原子写入递增副本 Markdown；失败时保留中间产物和日志，不创建或覆盖最终文件。

更新请求预算，按“1 次规划 + 每章写作/审稿/最多返工 + 1 次编辑 + 全文审稿/返工”计算安全上限。

- [ ] **Step 4: 运行流水线测试**

Run: `python -m pytest tests/test_two_agent_pipeline.py tests/test_config.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add src/asr_notes/two_agent_pipeline.py src/asr_notes/config.py tests/test_two_agent_pipeline.py tests/test_config.py
git commit -m "feat: orchestrate planned chapter note generation"
```

### Task 7: 操作文档、全量验证与真实批次验收

**Files:**
- Modify: `新增录音操作说明.md`
- Modify: `macOS操作说明.md`
- Test: all tests
- Generate: `feishu-notes/7.11-7.12-副本1笔记.md`

**Interfaces:**
- Consumes: completed pipeline.
- Produces: documented workflow and first accepted numbered note.

- [ ] **Step 1: 更新操作说明**

写明同批次重复运行会生成递增副本，ASR 与清洗缓存会复用，而规划、分章写作、编辑和审稿会重新执行。说明新增中间产物目录和失败恢复方式。

- [ ] **Step 2: 运行静态和单元验证**

Run:

```powershell
python -m pytest -q
python -m ruff check .
python -m compileall -q src tests
```

Expected: 全部测试通过、Ruff 无错误、编译无错误。

- [ ] **Step 3: 使用缓存重新生成真实批次**

Run:

```powershell
asr-notes run --source "data/7.11-7.12-副本" --confirm-cloud-upload
```

Expected: 复用已有转写与清洗缓存，生成 `feishu-notes/7.11-7.12-副本1笔记.md`。

- [ ] **Step 4: 验收真实文档**

检查：

- 所有课程蓝图章节均存在。
- 绝对评分法、GSB 评分法和二值判断法分别解释。
- 存在逻辑分区、教学式标题、概念到项目双线。
- 存在有效表格、提示框、术语速查、复盘清单和自测题。
- 仅复杂内容配图，不出现每章统一配图。
- 所有外部补充均带 `💡 拓展知识`。
- 无录音索引、时间戳、`mindmap` 或跨章重复。
- 每章和全文审稿记录均达到 80 分且无关键问题。

- [ ] **Step 5: 提交文档和代码收尾**

```powershell
git add 新增录音操作说明.md macOS操作说明.md
git commit -m "docs: explain reference-style numbered note workflow"
```
