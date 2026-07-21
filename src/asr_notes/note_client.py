from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, TypeVar

from openai import OpenAI
from pydantic import BaseModel, ValidationError

from asr_notes.asr_client import RequestBudget
from asr_notes.models import ReviewResult, StructuredNote
from asr_notes.quality import validate_structured_note
from asr_notes.storage import atomic_write_json

GENERATE_PROMPT_VERSION = "deepseek-note-generate-v5"
REPAIR_PROMPT_VERSION = "deepseek-note-repair-v1"
REVIEW_PROMPT_VERSION = "deepseek-note-review-v4"

NOTE_RULES = """你负责把录音转写整理成可审计的中文笔记。
不得虚构录音中没有的事实；推断必须标记为 inference。
不得使用录音之外的外部知识判断内容是否正确、过时或属于口误。
如果录音中的说法无法由输入证据确认，只能原样记录并标为需人工复核，不得自行给出外部事实作为纠正依据。
事实、决策和行动项必须引用输入中真实存在的 evidence segment_id 和完整时间范围。
evidence 仅供内部质量校验；最终文档不得展示录音 ID、segment ID、时间戳、来源列或原始转写索引。
行动项只有在原文明确给出时才能填写负责人和截止时间。
只输出合法 JSON，不要使用 Markdown 代码围栏或补充说明。
最终阶段必须输出 knowledge_sections 和至少一张 tables 表格；其他阶段保持 knowledge_sections 为空。
每个 knowledge_sections 条目对应一个独立知识点：paragraphs 保留该知识点正文，mermaid 紧随正文。
不得把多个可独立解释的概念合并为一个宽泛标题；例如绝对评分法、GSB评分法、二值判断法必须分别拆成独立知识点。
每个知识点必须填写 summary（一句话简单概括）、paragraphs（概念解释）和 extensions（拓展知识点）。
paragraphs 仅根据输入说明该概念是什么、如何判断、适用场景及与相近概念的区别；输入未涉及的部分不得用外部知识补全。
extensions 少于 4 项时使用列表；extensions 达到 4 项时必须同时填写 extension_table，并由表格展示附属知识点。
payload.sections 中的每个输入 section_id 都必须至少由一个知识点覆盖，不得因示例概念而忽略其他章节。
每个知识点必须在 source_section_ids 中填写其真实来源 section_id；禁止引用输入中不存在的 section_id。
mermaid 仅允许使用 flowchart TD、flowchart LR 或 sequenceDiagram；禁止 mindmap。
根据内容选择图表：流程用 flowchart，交互顺序用 sequenceDiagram，概念关系用简洁树状 flowchart。
每张图只围绕当前知识点，建议 3 至 8 个核心节点，可含少量直接相关拓展，不生成覆盖全文的复杂大图。
"""

ModelT = TypeVar("ModelT", bound=BaseModel)


class NoteClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        workspace: Path,
        *,
        sdk: Any | None = None,
        budget: RequestBudget | None = None,
    ) -> None:
        self.sdk = sdk if sdk is not None else OpenAI(api_key=api_key, base_url=base_url)
        self.model = model
        self.base_url = base_url
        self.workspace = workspace
        self.budget = budget

    @property
    def cache_identity(self) -> dict[str, str]:
        return {
            "provider": "deepseek",
            "model": self.model,
            "base_url": self.base_url,
            "generate_prompt": GENERATE_PROMPT_VERSION,
            "repair_prompt": REPAIR_PROMPT_VERSION,
            "review_prompt": REVIEW_PROMPT_VERSION,
        }

    def _consume_budget(self) -> None:
        if self.budget is not None:
            self.budget.consume()

    def _completion(self, system: str, user_payload: object) -> str:
        self._consume_budget()
        response = self.sdk.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": json.dumps(user_payload, ensure_ascii=False, sort_keys=True),
                },
            ],
            response_format={"type": "json_object"},
            reasoning_effort="high",
            extra_body={"thinking": {"type": "enabled"}},
        )
        choices = getattr(response, "choices", None)
        content = choices[0].message.content if choices else None
        if not isinstance(content, str) or not content.strip():
            raise ValueError("DeepSeek returned empty JSON content")
        return content

    @staticmethod
    def _schema_prompt(model_type: type[BaseModel]) -> str:
        schema = json.dumps(model_type.model_json_schema(), ensure_ascii=False, sort_keys=True)
        return f"目标 JSON Schema：{schema}"

    def _generate(self, stage: str, payload: object) -> str:
        system = (
            f"{NOTE_RULES}\n生成角色，提示词版本 {GENERATE_PROMPT_VERSION}。\n"
            f"{self._schema_prompt(StructuredNote)}"
        )
        return self._completion(system, {"stage": stage, "payload": payload})

    def _repair(
        self,
        stage: str,
        payload: object,
        previous_output: str,
        errors: list[str],
    ) -> str:
        system = (
            f"{NOTE_RULES}\n修正角色，提示词版本 {REPAIR_PROMPT_VERSION}。"
            "只修正错误清单指出的问题，保留其他正确内容，返回完整 JSON。\n"
            f"{self._schema_prompt(StructuredNote)}"
        )
        return self._completion(
            system,
            {
                "stage": stage,
                "payload": payload,
                "previous_output": previous_output,
                "validation_errors": errors,
            },
        )

    def _review(self, payload: object, note: StructuredNote) -> tuple[ReviewResult, str]:
        system = (
            "你是独立审稿角色。检查主题覆盖、重复、事实与推断边界、证据支持、"
            "知识点粒度是否足够细、并列概念是否分别成节、简单概括与概念解释是否完整、"
            "拓展内容是否重复以及 4 项以上拓展是否使用表格、"
            "所有输入章节是否均由知识点覆盖、是否存在只围绕示例概念而遗漏其他章节的情况、"
            "每个知识点图表是否紧扣正文且保持简洁、图表类型是否正确、表格选型和飞书排版质量；"
            "确认最终展示不含任何可见证据索引。只输出合法 JSON；"
            "不得使用录音之外的外部知识判断内容是否正确、过时或属于口误；"
            "没有问题时 issues 必须为空。"
            f"提示词版本 {REVIEW_PROMPT_VERSION}。\n{self._schema_prompt(ReviewResult)}"
        )
        content = self._completion(
            system,
            {"payload": payload, "note": note.model_dump(mode="json")},
        )
        try:
            return ReviewResult.model_validate_json(content), content
        except ValidationError as error:
            raise ValueError(f"invalid review JSON: {error}") from error

    @staticmethod
    def _parse_and_validate(
        content: str,
        payload: object,
        *,
        require_visuals: bool,
    ) -> tuple[StructuredNote | None, list[str]]:
        try:
            note = StructuredNote.model_validate_json(content)
        except ValidationError as error:
            return None, [f"invalid StructuredNote JSON: {error}"]
        return note, validate_structured_note(note, payload, require_visuals=require_visuals)

    @staticmethod
    def _fingerprint(stage: str, payload: object) -> str:
        encoded = json.dumps(
            {"stage": stage, "payload": payload},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()[:16]

    def _save_attempt(
        self,
        stage: str,
        payload: object,
        role: str,
        index: int,
        output: str,
        errors: list[str],
    ) -> None:
        fingerprint = self._fingerprint(stage, payload)
        atomic_write_json(
            self.workspace
            / "attempts"
            / f"{fingerprint}-{stage}-{role}-{index}.json",
            {
                "provider": "deepseek",
                "model": self.model,
                "prompt_version": {
                    "generate": GENERATE_PROMPT_VERSION,
                    "repair": REPAIR_PROMPT_VERSION,
                    "review": REVIEW_PROMPT_VERSION,
                },
                "output": output,
                "errors": errors,
            },
        )

    def _save_review(
        self, stage: str, payload: object, review: ReviewResult, raw_output: str
    ) -> None:
        fingerprint = self._fingerprint(stage, payload)
        atomic_write_json(
            self.workspace / "reviews" / f"{fingerprint}-{stage}.json",
            {
                "provider": "deepseek",
                "model": self.model,
                "prompt_version": REVIEW_PROMPT_VERSION,
                "issues": review.issues,
                "output": raw_output,
            },
        )

    def create_note(self, stage: str, payload: object) -> StructuredNote:
        require_visuals = stage == "final"
        content = self._generate(stage, payload)
        note, errors = self._parse_and_validate(
            content, payload, require_visuals=require_visuals
        )
        self._save_attempt(stage, payload, "generate", 0, content, errors)

        for repair_index in range(1, 3):
            if not errors:
                break
            content = self._repair(stage, payload, content, errors)
            note, errors = self._parse_and_validate(
                content, payload, require_visuals=require_visuals
            )
            self._save_attempt(stage, payload, "repair", repair_index, content, errors)

        if note is None or errors:
            raise ValueError(f"note validation failed after 2 repairs: {'; '.join(errors)}")

        if stage != "final":
            return note

        review, review_output = self._review(payload, note)
        self._save_review(stage, payload, review, review_output)
        if not review.issues:
            return note

        repaired_content = note.model_dump_json()
        repair_errors = [f"review issue: {issue}" for issue in review.issues]
        repaired_note: StructuredNote | None = note
        for repair_index in range(1, 3):
            repaired_content = self._repair(
                stage,
                payload,
                repaired_content,
                repair_errors,
            )
            repaired_note, repair_errors = self._parse_and_validate(
                repaired_content, payload, require_visuals=True
            )
            self._save_attempt(
                stage,
                payload,
                "review-repair",
                repair_index,
                repaired_content,
                repair_errors,
            )
            if repaired_note is not None and not repair_errors:
                return repaired_note
        raise ValueError(
            f"review repair failed validation after 2 repairs: {'; '.join(repair_errors)}"
        )
