import json
from pathlib import Path

from asr_notes.cleaning import clean_segment, load_glossary
from asr_notes.models import TranscriptSegment


def make_segment(**overrides) -> TranscriptSegment:
    values = {
        "recording_id": "r0001",
        "chunk_id": "r0001-c0001",
        "segment_id": "r0001-c0001-s0001",
        "start_ms": 0,
        "end_ms": 1000,
        "speaker_id": "A",
        "text_raw": "飞输文档",
    }
    values.update(overrides)
    return TranscriptSegment(**values)


def test_cleaning_preserves_raw_text_and_applies_glossary() -> None:
    result = clean_segment(make_segment(), {"飞输": "飞书"})

    assert result.segment.text_raw == "飞输文档"
    assert result.segment.text_clean == "飞书文档"
    assert result.review_flags == []


def test_cleaning_flags_unknown_speaker_low_confidence_and_numbers() -> None:
    segment = make_segment(
        speaker_id="UNKNOWN", confidence=0.4, text_raw="预算是 12000 元，7月20日确认"
    )

    result = clean_segment(segment, {})

    assert result.review_flags == [
        "unknown_speaker",
        "low_confidence",
        "verify_number_or_date",
    ]


def test_load_glossary_requires_string_mapping(tmp_path: Path) -> None:
    path = tmp_path / "glossary.json"
    path.write_text(json.dumps({"飞输": "飞书"}, ensure_ascii=False), encoding="utf-8")

    assert load_glossary(path) == {"飞输": "飞书"}
