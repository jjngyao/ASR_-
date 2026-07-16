from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    workspace: Path
    mimo_api_key: str
    deepseek_api_key: str
    asr_base_url: str
    note_base_url: str
    asr_model: str
    note_model: str
    max_audio_chunk_minutes: int
    max_api_requests: int

    @classmethod
    def load(cls, workspace: Path, *, load_env: bool = True) -> "Settings":
        if load_env:
            load_dotenv()
        mimo_api_key = os.environ.get("MIMO_API_KEY", "").strip()
        if not mimo_api_key:
            raise ValueError("MIMO_API_KEY is required")
        deepseek_api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        if not deepseek_api_key:
            raise ValueError("DEEPSEEK_API_KEY is required")
        return cls(
            workspace=workspace,
            mimo_api_key=mimo_api_key,
            deepseek_api_key=deepseek_api_key,
            asr_base_url=os.getenv("MIMO_BASE_URL", "https://api.xiaomimimo.com/v1"),
            note_base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
            asr_model=os.getenv("ASR_MODEL", "mimo-v2.5-asr"),
            note_model=os.getenv("NOTE_MODEL", "deepseek-v4-pro"),
            max_audio_chunk_minutes=int(os.getenv("MAX_AUDIO_CHUNK_MINUTES", "5")),
            max_api_requests=int(os.getenv("MAX_API_REQUESTS", "100")),
        )
