from __future__ import annotations

from typing import Any

from pydantic import BaseModel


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
