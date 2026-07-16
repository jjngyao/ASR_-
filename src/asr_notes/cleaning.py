from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from asr_notes.models import TranscriptSegment


@dataclass(frozen=True)
class CleanResult:
    segment: TranscriptSegment
    review_flags: list[str]


def load_glossary(path: Path) -> dict[str, str]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not all(
        isinstance(source, str) and isinstance(target, str) for source, target in raw.items()
    ):
        raise ValueError("glossary must be a JSON object mapping strings to strings")
    return raw


def clean_segment(segment: TranscriptSegment, glossary: dict[str, str]) -> CleanResult:
    text = segment.text_raw.strip()
    for source in sorted(glossary, key=len, reverse=True):
        text = text.replace(source, glossary[source])

    review_flags: list[str] = []
    if segment.speaker_id == "UNKNOWN":
        review_flags.append("unknown_speaker")
    if segment.confidence is not None and segment.confidence < 0.75:
        review_flags.append("low_confidence")
    if re.search(r"\d", text):
        review_flags.append("verify_number_or_date")

    cleaned = segment.model_copy(update={"text_clean": text})
    return CleanResult(segment=cleaned, review_flags=review_flags)

