from __future__ import annotations

import base64
import mimetypes
import time
from pathlib import Path
from threading import Lock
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
        self._lock = Lock()

    def consume(self) -> None:
        with self._lock:
            if self.used >= self.limit:
                raise BudgetExceeded("request budget exhausted")
            self.used += 1


class AsrClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        *,
        sdk: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_attempts: int = 3,
    ) -> None:
        self.sdk = sdk if sdk is not None else OpenAI(api_key=api_key, base_url=base_url)
        self.model = model
        self.sleep = sleep
        self.max_attempts = max_attempts

    def transcribe(self, path: Path) -> dict[str, Any]:
        mime_type = "audio/wav" if path.suffix.lower() == ".wav" else mimetypes.guess_type(path)[0]
        if mime_type is None:
            mime_type = "application/octet-stream"
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        data_url = f"data:{mime_type};base64,{encoded}"
        for attempt in range(self.max_attempts):
            try:
                response = self.sdk.chat.completions.create(
                    model=self.model,
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "input_audio",
                                    "input_audio": {"data": data_url},
                                }
                            ],
                        }
                    ],
                    extra_body={"asr_options": {"language": "auto"}},
                )
                raw = response.model_dump(mode="json")
                choices = raw.get("choices", [])
                content = choices[0].get("message", {}).get("content") if choices else None
                if not isinstance(content, str) or not content.strip():
                    raise ValueError("MiMo ASR returned no transcript text")
                return raw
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
