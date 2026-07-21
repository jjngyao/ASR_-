# 细粒度知识点笔记实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让最终笔记将每个概念拆成独立知识点，并完整呈现概括、解释、拓展、按阈值选用的表格和局部图表。

**Architecture:** 扩展 `KnowledgeSection` 的结构化字段，质量层确定性校验必填内容和4项表格阈值，渲染层按统一模板输出。生成与审稿提示词负责概念粒度和语义完整性，并通过提示词版本升级只失效最终笔记缓存。

**Tech Stack:** Python 3.11、Pydantic、pytest、DeepSeek OpenAI兼容API、Markdown、Mermaid

## Global Constraints

- 只使用录音证据，不补充外部知识。
- 每个概念单独成为 `###` 知识点。
- 每个知识点必须包含简单概括、概念解释、拓展知识和局部图表。
- 拓展知识达到4项时必须使用表格。
- 最终文档不得显示任何证据索引，不得使用 Mermaid `mindmap`。
- 复用现有 ASR、清洗、交接与章节草稿缓存。

---

### Task 1: 知识点结构、校验与渲染

**Files:**
- Modify: `src/asr_notes/models.py`
- Modify: `src/asr_notes/quality.py`
- Modify: `src/asr_notes/render.py`
- Test: `tests/test_quality.py`
- Test: `tests/test_render.py`

**Interfaces:**
- Produces: `KnowledgeSection.summary: str`
- Produces: `KnowledgeSection.extensions: list[str]`
- Produces: `KnowledgeSection.extension_table: NoteTable | None`

- [ ] **Step 1:** 先写失败测试，覆盖概括与解释必填、4项拓展必须有表格，以及统一 Markdown 顺序。
- [ ] **Step 2:** 运行 `python -m pytest tests/test_quality.py tests/test_render.py -q`，确认因字段或校验缺失而失败。
- [ ] **Step 3:** 实现模型字段、质量校验和渲染模板；表格存在时不重复渲染拓展列表。
- [ ] **Step 4:** 重新运行目标测试并确认通过。

### Task 2: 生成、审稿与缓存规则

**Files:**
- Modify: `src/asr_notes/note_client.py`
- Test: `tests/test_note_client.py`

**Interfaces:**
- Produces: `GENERATE_PROMPT_VERSION = "deepseek-note-generate-v4"`
- Consumes: `StructuredNote` 的新知识点 JSON Schema

- [ ] **Step 1:** 写失败测试，断言生成提示词要求独立拆分概念、四部分结构和4项表格阈值，审稿提示词检查相同规则。
- [ ] **Step 2:** 运行对应测试，确认旧提示词失败。
- [ ] **Step 3:** 更新生成与审稿提示词并提升生成提示词版本。
- [ ] **Step 4:** 运行全量测试、Ruff 和 compileall。

### Task 3: 合并并重新生成最终笔记

**Files:**
- Runtime input: `workspace/other/product/7.11-7.12-副本/`
- Runtime output: `feishu-notes/7.11-7.12-副本笔记.md`

- [ ] **Step 1:** 合并已验证实现到 `master`。
- [ ] **Step 2:** 运行批次并检查日志，确认60份转写缓存全部复用且不调用 MiMo。
- [ ] **Step 3:** 验收绝对评分法、GSB评分法、二值判断法为独立标题；逐知识点检查概括、解释、拓展和图表。
- [ ] **Step 4:** 验收4项以上拓展使用表格、可见索引为0、`mindmap`为0。
