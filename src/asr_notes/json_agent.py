from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, TypeVar

from openai import OpenAI
from pydantic import BaseModel, ValidationError

from asr_notes.asr_client import RequestBudget
from asr_notes.storage import atomic_write_json

ModelT = TypeVar("ModelT", bound=BaseModel)

SHARED_RULES = """只依据录音转写输入工作，不得补充外部知识或虚构事实。
无法确认的内容必须保留并标记为需要人工复核。
只输出符合目标 JSON Schema 的合法 JSON，不要输出 Markdown 代码围栏或说明文字。"""


class JsonAgent:
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        *,
        role: str,
        prompt_version: str,
        workspace: Path,
        budget: RequestBudget,
        instructions: str = "",
        sdk: Any | None = None,
    ) -> None:
        self.sdk = sdk if sdk is not None else OpenAI(api_key=api_key, base_url=base_url)
        self.model = model
        self.base_url = base_url
        self.role = role
        self.prompt_version = prompt_version
        self.workspace = workspace
        self.budget = budget
        self.instructions = instructions.strip()

    @property
    def cache_identity(self) -> dict[str, str]:
        return {
            "provider": "deepseek",
            "model": self.model,
            "base_url": self.base_url,
            "role": self.role,
            "prompt_version": self.prompt_version,
            "instructions_sha256": hashlib.sha256(
                self.instructions.encode("utf-8")
            ).hexdigest(),
        }

    def _completion(self, system: str, payload: object) -> str:
        self.budget.consume()
        response = self.sdk.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": json.dumps(payload, ensure_ascii=False, sort_keys=True),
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

    def _system_prompt(self, model_type: type[BaseModel], *, repair: bool) -> str:
        schema = json.dumps(model_type.model_json_schema(), ensure_ascii=False, sort_keys=True)
        action = "修正上一份输出，只处理错误清单，返回完整 JSON。" if repair else "完成当前角色任务。"
        return (
            f"{SHARED_RULES}\n角色：{self.role}。提示词版本：{self.prompt_version}。"
            f"{action}\n角色任务：{self.instructions}\n目标 JSON Schema：{schema}"
        )

    def _save_attempt(
        self,
        stage: str,
        index: int,
        output: str,
        errors: list[str],
    ) -> None:
        digest = hashlib.sha256(f"{self.role}:{stage}".encode()).hexdigest()[:12]
        atomic_write_json(
            self.workspace
            / "notes"
            / "attempts"
            / self.role
            / f"{digest}-{stage}-{index}.json",
            {
                "provider": "deepseek",
                "model": self.model,
                "role": self.role,
                "prompt_version": self.prompt_version,
                "output": output,
                "errors": errors,
            },
        )

    def create(self, model_type: type[ModelT], stage: str, payload: object) -> ModelT:
        content = self._completion(
            self._system_prompt(model_type, repair=False),
            {"stage": stage, "payload": payload},
        )
        for index in range(3):
            try:
                result = model_type.model_validate_json(content)
                self._save_attempt(stage, index, content, [])
                return result
            except (ValidationError, ValueError) as error:
                errors = [str(error)]
                self._save_attempt(stage, index, content, errors)
                if index == 2:
                    raise ValueError(
                        f"{self.role} output invalid after 2 repairs: {error}"
                    ) from error
                content = self._completion(
                    self._system_prompt(model_type, repair=True),
                    {
                        "stage": stage,
                        "payload": payload,
                        "previous_output": content,
                        "validation_errors": errors,
                    },
                )
        raise RuntimeError("unreachable")
