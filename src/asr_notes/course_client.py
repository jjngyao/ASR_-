from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, TypeVar

from openai import OpenAI
from pydantic import BaseModel, ValidationError

from asr_notes.asr_client import RequestBudget
from asr_notes.course_models import (
    ChapterDraft,
    ChapterPlan,
    CourseBlueprint,
    CourseDocument,
    ScoredReview,
)
from asr_notes.storage import atomic_write_json

ModelT = TypeVar("ModelT", bound=BaseModel)

PROMPT_VERSION = "reference-course-v1"
BASE_RULES = """只输出符合目标 JSON Schema 的合法 JSON，不要输出代码围栏或额外说明。
录音内容是正文事实与讲师观点的唯一依据，不得改变讲师原意。
允许补充帮助理解的通用知识，但必须放入 kind=extension 且标题为“💡 拓展知识”的内容块，禁止伪装成讲师原话。
最终展示不得包含录音 ID、分段 ID、时间戳、证据链接或原始转写索引。
仿照参考课程笔记的写作方法：建立递进式学习路径，采用概念原理到项目实操的双线结构，使用教学式标题、对比表、提示框、术语速查、复盘清单和自测题。
图表必须由内容关系决定，不得强制每章配图；禁止 mindmap 和覆盖全文的复杂总览图。"""

PLANNER_RULES = """你是课程规划智能体。只生成课程蓝图，不写最终正文。
覆盖全部有效输入章节，过滤纯寒暄和无意义重复；按知识依赖划分逻辑分区和章节。
为每章列出学习目标、必讲主题、来源章节、建议内容块和可选图表。
必须规划术语速查、易混概念辨析、复盘清单和自测题。"""

CHAPTER_RULES = """你是分章写作智能体。只撰写给定章节，不读取或扩写无关章节。
先解释概念是什么，再说明原理、判断方法、适用场景、录音案例和项目实践。
根据内容选择定义、原理、步骤、案例、表格、提示框、小结或拓展知识，禁止机械凑齐元素。
只有流程、分类、层级、因果或交互顺序需要图表；简单知识点的 mermaid 必须为 null。"""

EDITOR_RULES = """你是全文编辑智能体。合并已通过审稿的章节，统一分区、标题编号、术语、语气和排版。
删除跨章节重复和换句话重复，保持递进关系；生成术语速查表、易混概念辨析、复盘清单、自测题和项目实践建议。
不得新增未标记的外部事实，也不得删除已规划的有效录音主题。"""

REVIEW_RULES = """你是独立审稿智能体。使用 100 分制评分，80 分为通过线。
评分维度：内容覆盖与准确性25分、概念解释深度20分、参考文档写法相似度20分、案例与拓展质量15分、表格与提示框有效性10分、图表有效性5分、全文一致性5分。
曲解录音、遗漏必讲主题、外部补充未标记、出现可见来源索引均写入 critical_issues；其他改进写入 revision_requests。"""


class CourseClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        workspace: Path,
        *,
        budget: RequestBudget,
        sdk: Any | None = None,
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
            "prompt_version": PROMPT_VERSION,
        }

    def _completion(self, system: str, payload: object) -> str:
        self.budget.consume()
        response = self.sdk.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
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

    def _prompt(self, role_rules: str, model_type: type[BaseModel], *, repair: bool) -> str:
        action = "修正上一份输出中的结构错误并返回完整 JSON。" if repair else "完成当前阶段任务。"
        schema = json.dumps(model_type.model_json_schema(), ensure_ascii=False)
        return f"{BASE_RULES}\n{role_rules}\n{action}\n提示词版本：{PROMPT_VERSION}\n目标 JSON Schema：{schema}"

    def _save_attempt(
        self, stage: str, index: int, output: str, errors: list[str]
    ) -> None:
        digest = hashlib.sha256(stage.encode()).hexdigest()[:12]
        atomic_write_json(
            self.workspace / "attempts" / f"{digest}-{stage}-{index}.json",
            {
                "model": self.model,
                "prompt_version": PROMPT_VERSION,
                "output": output,
                "errors": errors,
            },
        )

    def _call(
        self,
        stage: str,
        role_rules: str,
        payload: object,
        model_type: type[ModelT],
    ) -> ModelT:
        content = self._completion(self._prompt(role_rules, model_type, repair=False), payload)
        for index in range(3):
            try:
                result = model_type.model_validate_json(content)
                self._save_attempt(stage, index, content, [])
                return result
            except (ValidationError, ValueError) as error:
                errors = [str(error)]
                self._save_attempt(stage, index, content, errors)
                if index == 2:
                    raise ValueError(f"{stage} output invalid after 2 repairs: {error}") from error
                content = self._completion(
                    self._prompt(role_rules, model_type, repair=True),
                    {
                        "payload": payload,
                        "previous_output": content,
                        "validation_errors": errors,
                    },
                )
        raise RuntimeError("unreachable")

    def plan_course(self, payload: dict[str, object]) -> CourseBlueprint:
        return self._call("planner", PLANNER_RULES, payload, CourseBlueprint)

    def write_chapter(
        self, plan: ChapterPlan, source_payload: dict[str, object]
    ) -> ChapterDraft:
        return self._call(
            f"write-{plan.chapter_id}",
            CHAPTER_RULES,
            {"plan": plan.model_dump(mode="json"), "source": source_payload},
            ChapterDraft,
        )

    def review_chapter(self, plan: ChapterPlan, draft: ChapterDraft) -> ScoredReview:
        return self._call(
            f"review-{plan.chapter_id}",
            REVIEW_RULES,
            {"plan": plan.model_dump(mode="json"), "draft": draft.model_dump(mode="json")},
            ScoredReview,
        )

    def revise_chapter(
        self, plan: ChapterPlan, draft: ChapterDraft, review: ScoredReview
    ) -> ChapterDraft:
        return self._call(
            f"revise-{plan.chapter_id}",
            CHAPTER_RULES,
            {
                "plan": plan.model_dump(mode="json"),
                "draft": draft.model_dump(mode="json"),
                "review": review.model_dump(mode="json"),
            },
            ChapterDraft,
        )

    def edit_course(
        self, blueprint: CourseBlueprint, chapters: list[ChapterDraft]
    ) -> CourseDocument:
        return self._call(
            "edit-course",
            EDITOR_RULES,
            {
                "blueprint": blueprint.model_dump(mode="json"),
                "chapters": [chapter.model_dump(mode="json") for chapter in chapters],
            },
            CourseDocument,
        )

    def review_course(self, document: CourseDocument) -> ScoredReview:
        return self._call(
            "review-course",
            REVIEW_RULES,
            {"document": document.model_dump(mode="json")},
            ScoredReview,
        )

    def revise_course(
        self, document: CourseDocument, review: ScoredReview
    ) -> CourseDocument:
        return self._call(
            "revise-course",
            EDITOR_RULES,
            {
                "document": document.model_dump(mode="json"),
                "review": review.model_dump(mode="json"),
            },
            CourseDocument,
        )
