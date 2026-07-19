from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from asr_notes.models import NoteItem


class CleanParagraph(BaseModel):
    paragraph_id: str = Field(min_length=1)
    text: str = Field(min_length=1)


class IndexedClaim(BaseModel):
    text: str = Field(min_length=1)
    paragraph_ids: list[str] = Field(min_length=1)


class ContentIndexEntry(BaseModel):
    topic: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    paragraph_ids: list[str] = Field(min_length=1)


class RecordingHandoff(BaseModel):
    recording_id: str = Field(min_length=1)
    filename: str = Field(min_length=1)
    topic_candidates: list[str] = Field(min_length=1)
    key_facts: list[IndexedClaim]
    decisions: list[IndexedClaim]
    actions: list[IndexedClaim]
    content_index: list[ContentIndexEntry] = Field(min_length=1)
    review_flags: list[str]


class CleanerResult(BaseModel):
    recording_id: str = Field(min_length=1)
    filename: str = Field(min_length=1)
    paragraphs: list[CleanParagraph] = Field(min_length=1)
    handoff: RecordingHandoff

    @model_validator(mode="after")
    def validate_identity(self) -> "CleanerResult":
        if self.handoff.recording_id != self.recording_id:
            raise ValueError("handoff recording_id must match cleaner result")
        if self.handoff.filename != self.filename:
            raise ValueError("handoff filename must match cleaner result")
        return self


class OutlineSection(BaseModel):
    section_id: str = Field(pattern=r"^s\d{4}$")
    title: str = Field(min_length=1)
    purpose: str = Field(min_length=1)
    recording_ids: list[str] = Field(min_length=1)
    paragraph_ids: list[str] = Field(min_length=1)


class BatchOutline(BaseModel):
    title: str = Field(min_length=1)
    themes: list[str] = Field(min_length=1)
    sections: list[OutlineSection] = Field(min_length=1)


class SectionDraft(BaseModel):
    section_id: str = Field(pattern=r"^s\d{4}$")
    title: str = Field(min_length=1)
    summary: list[str]
    items: list[NoteItem]
    review_flags: list[str]
