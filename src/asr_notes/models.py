from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class EvidenceRef(BaseModel):
    recording_id: str
    segment_id: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_time_range(self) -> "EvidenceRef":
        if self.end_ms < self.start_ms:
            raise ValueError("end_ms must be greater than or equal to start_ms")
        return self


class TranscriptSegment(BaseModel):
    recording_id: str
    chunk_id: str
    segment_id: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    speaker_id: str
    text_raw: str
    text_clean: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def validate_time_range(self) -> "TranscriptSegment":
        if self.end_ms < self.start_ms:
            raise ValueError("end_ms must be greater than or equal to start_ms")
        return self


class NoteItem(BaseModel):
    kind: Literal["fact", "opinion", "decision", "action", "question", "inference"]
    text: str
    owner: str | None = None
    due_date: str | None = None
    evidence: list[EvidenceRef]


class MindMapNode(BaseModel):
    id: str
    label: str
    parent_id: str | None = None
    evidence: list[EvidenceRef] = Field(default_factory=list)


class NoteTableRow(BaseModel):
    cells: list[str]
    evidence: list[EvidenceRef] = Field(default_factory=list)


class NoteTable(BaseModel):
    title: str
    headers: list[str]
    rows: list[NoteTableRow]


class KnowledgeSection(BaseModel):
    title: str
    summary: str = ""
    paragraphs: list[str]
    extensions: list[str] = Field(default_factory=list)
    extension_table: NoteTable | None = None
    mermaid: str
    source_section_ids: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRef] = Field(default_factory=list)


class ReviewResult(BaseModel):
    issues: list[str]


class StructuredNote(BaseModel):
    title: str
    summary: list[str]
    items: list[NoteItem]
    review_flags: list[str]
    mind_map: list[MindMapNode] = Field(default_factory=list)
    tables: list[NoteTable] = Field(default_factory=list)
    knowledge_sections: list[KnowledgeSection] = Field(default_factory=list)
