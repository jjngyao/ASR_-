from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    workspace: Path
    api_key: str
    asr_model: str
    note_model: str
    max_audio_chunk_minutes: int
    max_api_requests: int

    @classmethod
    def load(cls, workspace: Path, *, load_env: bool = True) -> "Settings":
        if load_env:
            load_dotenv()
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required")
        return cls(
            workspace=workspace,
            api_key=api_key,
            asr_model=os.getenv("ASR_MODEL", "gpt-4o-transcribe-diarize"),
            note_model=os.getenv("NOTE_MODEL", "gpt-5-mini"),
            max_audio_chunk_minutes=int(os.getenv("MAX_AUDIO_CHUNK_MINUTES", "15")),
            max_api_requests=int(os.getenv("MAX_API_REQUESTS", "100")),
        )

