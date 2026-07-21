# 笔记图表与证据隐藏实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 最终飞书 Markdown 隐藏全部证据索引，并在每个知识点正文后输出一张简洁的 Mermaid 关系图、流程图或时序图。

**Architecture:** 内部 `evidence` 继续参与质量校验，展示层不再渲染。为 `StructuredNote` 增加知识点章节模型，每个章节绑定正文和一张 Mermaid 图；最终生成与审稿提示词共同约束图表类型，质量层确定性拒绝 `mindmap` 和缺图章节。

**Tech Stack:** Python 3.11、Pydantic、pytest、OpenAI 兼容 DeepSeek API、Mermaid Markdown

## Global Constraints

- 最终 Markdown 不展示录音 ID、segment ID、证据时间戳或原始转写索引。
- 内部结构化 JSON 保留 evidence 字段。
- 每个三级知识点包含一张图，使用 `flowchart TD/LR` 或 `sequenceDiagram`。
- 禁止 Mermaid `mindmap`，单图保持简洁。
- 新批次来源固定为 `data/7.11-7.12-副本`，输出为 `feishu-notes/7.11-7.12-副本笔记.md`。

---

### Task 1: 最终文档隐藏证据

**Files:**
- Modify: `src/asr_notes/render.py`
- Modify: `src/asr_notes/note_client.py`
- Test: `tests/test_render.py`

**Interfaces:**
- Consumes: `StructuredNote.items[*].evidence`
- Produces: `render_markdown(note: StructuredNote) -> str`，输出中不含证据文本

- [ ] **Step 1: 写失败测试**

在 `tests/test_render.py` 断言输出不含 recording ID、segment ID、时间戳、“来源”列和“原始转写索引”。

- [ ] **Step 2: 验证测试按预期失败**

Run: `python -m pytest tests/test_render.py -q`
Expected: FAIL，旧渲染器仍输出证据尾注和索引章节。

- [ ] **Step 3: 实现最小改动**

删除 `_bullet()` 的证据后缀、行动项来源列和 `_all_evidence()` 对应的文末索引渲染；在最终生成规则中加入“证据仅供内部校验，禁止输出”。

- [ ] **Step 4: 验证通过**

Run: `python -m pytest tests/test_render.py -q`
Expected: PASS。

### Task 2: 知识点与局部图表绑定

**Files:**
- Modify: `src/asr_notes/models.py`
- Modify: `src/asr_notes/quality.py`
- Modify: `src/asr_notes/render.py`
- Modify: `src/asr_notes/note_client.py`
- Test: `tests/test_quality.py`
- Test: `tests/test_render.py`
- Test: `tests/test_note_client.py`

**Interfaces:**
- Produces: `KnowledgeSection(title: str, paragraphs: list[str], mermaid: str, evidence: list[EvidenceRef])`
- Produces: `StructuredNote.knowledge_sections: list[KnowledgeSection]`
- Consumes: 最终 DeepSeek JSON 中的知识点章节

- [ ] **Step 1: 写失败测试**

覆盖三个行为：每个知识点按 `###` 输出且图紧随正文；缺少图时报质量错误；包含 `mindmap` 时报质量错误。

- [ ] **Step 2: 验证测试按预期失败**

Run: `python -m pytest tests/test_quality.py tests/test_render.py -q`
Expected: FAIL，模型尚无 `knowledge_sections`。

- [ ] **Step 3: 实现结构和校验**

新增 `KnowledgeSection`，最终阶段要求至少一个章节、每章非空 Mermaid，首行仅允许 `flowchart TD`、`flowchart LR` 或 `sequenceDiagram`，并拒绝 `mindmap`。

- [ ] **Step 4: 实现渲染和提示词**

渲染器按 `### <编号>. <知识点>` 输出段落及 Mermaid 代码块；提示词要求按内容选择流程、时序或关系图，每图建议 3 至 8 个核心节点，不生成全局放射图。

- [ ] **Step 5: 验证通过**

Run: `python -m pytest tests/test_quality.py tests/test_render.py tests/test_note_client.py -q`
Expected: PASS。

### Task 3: 全量验证并运行新批次

**Files:**
- Runtime input: `data/7.11-7.12-副本/`
- Runtime output: `feishu-notes/7.11-7.12-副本笔记.md`

- [ ] **Step 1: 运行完整测试与静态检查**

Run: `python -m pytest -q && python -m ruff check src tests && python -m compileall -q src tests`
Expected: 全部退出码为 0。

- [ ] **Step 2: 运行批次**

Run: `asr-notes run --source "data/7.11-7.12-副本" --confirm-cloud-upload`
Expected: 输出 `feishu-notes/7.11-7.12-副本笔记.md`。

- [ ] **Step 3: 验收最终文档**

断言不存在 `mindmap`、录音 ID、segment ID、“原始转写证据索引”；每个知识点均紧随一个 Mermaid 图，且原始4个录音均有对应中间产物。

- [ ] **Step 4: 提交实现**

Run: `git add src tests docs && git commit -m "feat: hide evidence and add focused knowledge diagrams"`
Expected: 提交成功，运行产物继续由 `.gitignore` 排除。
