from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class PdfContentItem(BaseModel):
    document_id: str
    page_number: int
    original_text: str
    english_text: str | None = None
    language: str
    content_type: str
    source: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class Chunk(BaseModel):
    chunk_id: str
    document_id: str
    page_number: int
    original_text: str
    english_text: str
    language: str
    content_type: str
    source: str
    metadata: dict[str, Any]
    embedding: list[float] | None = None
