from asr_notes.chunk_transcripts import ChunkTranscript
from asr_notes.transcript_merge import merge_chunk_texts


def chunk(chunk_id: str, start_ms: int, end_ms: int, text: str) -> ChunkTranscript:
    return ChunkTranscript(
        batch_name="batch",
        recording_id="r-1",
        filename="one.mp3",
        chunk_id=chunk_id,
        start_ms=start_ms,
        end_ms=end_ms,
        audio_sha256=chunk_id,
        asr_model="asr",
        strategy_version="strategy",
        text=text,
    )


def test_merge_removes_only_reliable_boundary_duplicate() -> None:
    repeated = "这部分继续讨论产品方案并且形成最终结论"
    result = merge_chunk_texts(
        [
            chunk("c1", 0, 100_000, f"今天先介绍背景。{repeated}"),
            chunk("c2", 70_000, 170_000, f"{repeated}。下一项是排期"),
        ]
    )

    assert result.text.count(repeated) == 1
    assert "下一项是排期" in result.text
    assert result.review_flags == []


def test_merge_preserves_unmatched_boundary_and_marks_review() -> None:
    result = merge_chunk_texts(
        [
            chunk("c1", 0, 100_000, "第一片最后仍然有重要信息"),
            chunk("c2", 70_000, 170_000, "第二片从另一句话开始"),
        ]
    )

    assert "第一片最后仍然有重要信息" in result.text
    assert "第二片从另一句话开始" in result.text
    assert len(result.review_flags) == 1
    assert "c1" in result.review_flags[0]
    assert "c2" in result.review_flags[0]


def test_merge_orders_chunks_by_time() -> None:
    result = merge_chunk_texts(
        [
            chunk("c2", 70_000, 170_000, "后面的独立内容"),
            chunk("c1", 0, 100_000, "前面的独立内容"),
        ]
    )

    assert result.text.index("前面的独立内容") < result.text.index("后面的独立内容")


def test_merge_preserves_chunk_review_flags() -> None:
    item = chunk("c1", 0, 100_000, "[该切片无可识别语音]")
    item.review_flags = ["人工确认该切片是否为空音频"]

    result = merge_chunk_texts([item])

    assert result.review_flags == ["人工确认该切片是否为空音频"]
