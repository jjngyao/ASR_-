from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from openai import OpenAI


class BudgetExceeded(RuntimeError):
    pass


class RequestBudget:
    def __init__(self, limit: int) -> None:
        if limit <= 0:
            raise ValueError("request budget limit must be positive")
        self.limit = limit
        self.used = 0

    def consume(self) -> None:
        if self.used >= self.limit:
            raise BudgetExceeded("request budget exhausted")
        self.used += 1


class AsrClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        sdk: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_attempts: int = 3,
    ) -> None:
        self.sdk = sdk if sdk is not None else OpenAI(api_key=api_key)
        self.model = model
        self.sleep = sleep
        self.max_attempts = max_attempts

    def transcribe(self, path: Path) -> dict[str, Any]:
        for attempt in range(self.max_attempts):
            try:
                with path.open("rb") as audio:
                    response = self.sdk.audio.transcriptions.create(
                        model=self.model,
                        file=audio,
                        response_format="diarized_json",
                        chunking_strategy="auto",
                        language="zh",
                    )
                return response.model_dump(mode="json")
            except Exception as error:
                if not self._is_retryable(error) or attempt + 1 >= self.max_attempts:
                    raise
                self.sleep(float(2**attempt))
        raise RuntimeError("unreachable")

    @staticmethod
    def _is_retryable(error: Exception) -> bool:
        status_code = getattr(error, "status_code", None)
        return status_code in {408, 409, 429} or (
            isinstance(status_code, int) and status_code >= 500
        )

