from __future__ import annotations

import re

from pydantic import BaseModel, Field

from asr_notes.chunk_transcripts import ChunkTranscript

CJK = re.compile(r"[\u3400-\u9fff]")


class MergedTranscript(BaseModel):
    recording_id: str = Field(min_length=1)
    filename: str = Field(min_length=1)
    text: str = Field(min_length=1)
    review_flags: list[str]


def _normalized_with_positions(text: str) -> tuple[str, list[int]]:
    characters: list[str] = []
    positions: list[int] = []
    for index, character in enumerate(text):
        if character.isspace():
            continue
        characters.append(character)
        positions.append(index)
    return "".join(characters), positions


def _reliable_prefix_cut(previous: str, current: str) -> int | None:
    previous_normalized, _ = _normalized_with_positions(previous[-4_000:])
    current_normalized, current_positions = _normalized_with_positions(current[:4_000])
    maximum = min(len(previous_normalized), len(current_normalized))
    for length in range(maximum, 11, -1):
        candidate = current_normalized[:length]
        threshold = 12 if CJK.search(candidate) else 30
        if length < threshold:
            continue
        if previous_normalized.endswith(candidate):
            return current_positions[length - 1] + 1
    return None


def merge_chunk_texts(chunks: list[ChunkTranscript]) -> MergedTranscript:
    if not chunks:
        raise ValueError("cannot merge an empty chunk transcript list")
    ordered = sorted(chunks, key=lambda item: (item.start_ms, item.chunk_id))
    recording_id = ordered[0].recording_id
    filename = ordered[0].filename
    if any(item.recording_id != recording_id for item in ordered):
        raise ValueError("chunk transcripts must belong to one recording")
    text = ordered[0].text.strip()
    review_flags: list[str] = list(ordered[0].review_flags)
    previous = ordered[0]
    for current in ordered[1:]:
        review_flags.extend(current.review_flags)
        cut = _reliable_prefix_cut(text, current.text)
        if cut is None:
            review_flags.append(
                f"未可靠识别重叠文本，请人工复核 {previous.chunk_id} → {current.chunk_id}"
            )
            addition = current.text.strip()
        else:
            addition = current.text[cut:].strip()
        if addition:
            text = f"{text.rstrip()}\n{addition}"
        previous = current
    return MergedTranscript(
        recording_id=recording_id,
        filename=filename,
        text=text,
        review_flags=review_flags,
    )
