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


class IngestResponse(BaseModel):
    document_id: str
    chunk_count: int
    stored_at: str


class QueryRequest(BaseModel):
    query: str
    top_k: int = 5
    metadata_filter: dict[str, Any] | None = None


class QueryResultItem(BaseModel):
    chunk_id: str
    document_id: str
    page_number: int
    english_text: str
    original_text: str
    language: str
    content_type: str
    source: str
    score: float
    metadata: dict[str, Any]

class QueryResponse(BaseModel):
    query: str
    results: list[QueryResultItem]

class QueryToBuilderResponse(BaseModel):
    success: bool
    scheme_builder_json: dict[str, Any] | None = None
    error: str | None = None
