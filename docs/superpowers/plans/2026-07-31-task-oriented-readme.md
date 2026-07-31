# Task-Oriented README Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the current project and platform documentation with one task-oriented `README.md` that a first-time Windows or macOS user can follow from installation through generating and checking a note.

**Architecture:** Keep one canonical, platform-neutral workflow and split only the commands that differ between PowerShell and Bash. Derive every behavioral claim from the current CLI, configuration, path-resolution, chunking, inventory, and pipeline code, then remove the two superseded platform guides.

**Tech Stack:** GitHub-flavored Markdown, Python 3.11+, Typer CLI, PowerShell, Bash, pytest, Ruff

## Global Constraints

- Write the user-facing README in concise Chinese.
- The standard GitHub entrypoint is the repository-root `README.md`.
- A first-time user must be able to install, configure, run, resume, find output, and troubleshoot without opening another guide.
- Keep Windows PowerShell commands and macOS Bash commands visibly separate.
- Do not modify application code, configuration, tests, or generated runtime artifacts.
- Do not expose or invent API keys, external facts, or capabilities not verified in the current checkout.

---

### Task 1: Consolidate the user documentation

**Files:**
- Modify: `README.md`
- Delete: `新增录音操作说明.md`
- Delete: `macOS操作说明.md`

**Interfaces:**
- Consumes: `asr-notes doctor`, `asr-notes run --source <data一级子文件夹> --confirm-cloud-upload`, `.env.example`, and the current runtime directory contracts.
- Produces: one canonical GitHub README and no standalone Windows or macOS operation guide.

- [ ] **Step 1: Replace README with the task-oriented structure**

  Write these sections in order: project purpose; input-to-output flow; preflight checklist; Windows setup; macOS setup; first batch walkthrough; later batches; resume and repeated output behavior; output directories; result checklist; security and cost controls; troubleshooting; developer verification.

  Use the verified values: Python `>=3.11`; supported formats `wav`, `mp3`, `m4a`, `mp4`, `mpeg`, `mpga`, `ogg`, `webm`, `flac`; MP3 chunks at 48 kbps, mono, 16 kHz; maximum 6.5 MiB and 12 minutes; 30-second overlap; default `MAX_AUDIO_CHUNK_MINUTES=5`; default `MAX_API_REQUESTS=300`; MiMo ASR and DeepSeek note generation.

  Include complete copyable commands for both platforms, using `D:\My_projects\ASR-text` only as the clearly labeled Windows example path and `$HOME/Projects/ASR-text` only as the clearly labeled macOS example path.

- [ ] **Step 2: Preserve the full everyday workflow**

  Explain that each `data/<批次名>` first-level directory produces one note; the directory name becomes the output filename; identical audio is hash-deduplicated; interrupted incomplete runs can resume by repeating the same command; successful repeated runs create `<批次名>1笔记.md`, `<批次名>2笔记.md`, and so on; paid cache directories should not be casually deleted.

  Describe the current course-generation stages: chunking, MiMo transcription, conservative overlap merge, per-recording cleaning, indexed planning and section preparation, course planning, chapter writing and scored review, full-document editing and review, and final Feishu Markdown rendering.

- [ ] **Step 3: Remove the superseded platform guides**

  Delete `新增录音操作说明.md` and `macOS操作说明.md` only after all still-valid operational guidance is present in `README.md`.

- [ ] **Step 4: Review the documentation diff**

  Run: `git diff -- README.md "新增录音操作说明.md" "macOS操作说明.md"`

  Expected: one rewritten README and two deleted guides, with no application-code changes.

### Task 2: Verify accuracy and usability

**Files:**
- Verify: `README.md`
- Verify: `src/asr_notes/cli.py`
- Verify: `src/asr_notes/config.py`
- Verify: `src/asr_notes/inventory.py`
- Verify: `src/asr_notes/source_job.py`
- Verify: `src/asr_notes/size_chunks.py`
- Verify: `src/asr_notes/two_agent_pipeline.py`

**Interfaces:**
- Consumes: the README produced by Task 1 and current code contracts.
- Produces: evidence that the instructions match the checkout and that no stale platform guide remains.

- [ ] **Step 1: Check Markdown and stale references**

  Run: `git diff --check`

  Expected: no whitespace errors.

  Run: `rg -n "新增录音操作说明|macOS操作说明|MAX_API_REQUESTS=150|MAX_AUDIO_CHUNK_MINUTES=12" README.md src tests`

  Expected: no stale README references or obsolete configuration examples; historical design and plan files may retain historical values only when clearly scoped as history.

- [ ] **Step 2: Confirm CLI and configuration facts**

  Run: `python -m pytest -q tests/test_cli.py tests/test_config.py tests/test_inventory.py tests/test_source_job.py tests/test_size_chunks.py`

  Expected: all selected tests pass.

- [ ] **Step 3: Run repository validation**

  Run: `python -m pytest -q`

  Expected: all tests pass.

  Run: `python -m ruff check src tests`

  Expected: `All checks passed!`

  Run: `python -m compileall -q src tests`

  Expected: exit code 0 with no compile errors.

- [ ] **Step 4: Perform a first-time-reader checklist**

  Verify from README alone that a reader can answer: what the project produces; what is uploaded; what must be installed; where keys go; how to create a batch; which command starts processing; how to find the result; how reruns are named; how to resume; where logs live; and what must never be committed.

- [ ] **Step 5: Inspect final Git state**

  Run: `git status --short`

  Expected: only `README.md`, the two deleted platform guides, this implementation plan, and the pre-existing untracked `.codex_tmp/` are present.
