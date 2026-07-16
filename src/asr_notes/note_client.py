from __future__ import annotations

import json
from typing import Any

from openai import OpenAI

from asr_notes.asr_client import RequestBudget
from asr_notes.models import StructuredNote

NOTE_INSTRUCTIONS = """你负责把录音转写整理成可审计的中文笔记。
不得虚构录音中没有的事实；推断必须标记为 inference。
必须原样保留输入中的 evidence 引用 ID。
事实、决策和行动项必须带 evidence；不确定信息写入 review_flags。
行动项仅在原文明确给出时填写负责人和截止时间。"""


class NoteClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        sdk: Any | None = None,
        budget: RequestBudget | None = None,
    ) -> None:
        self.sdk = sdk if sdk is not None else OpenAI(api_key=api_key)
        self.model = model
        self.budget = budget

    def create_note(self, stage: str, payload: object) -> StructuredNote:
        if self.budget is not None:
            self.budget.consume()
        response = self.sdk.responses.parse(
            model=self.model,
            instructions=NOTE_INSTRUCTIONS,
            input=json.dumps(
                {"stage": stage, "payload": payload},
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            ),
            text_format=StructuredNote,
            store=False,
        )
        if response.output_parsed is None:
            raise ValueError("note model returned no structured output")
        return response.output_parsed
