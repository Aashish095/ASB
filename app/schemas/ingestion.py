from typing import Any

from pydantic import BaseModel, Field


class IngestResponse(BaseModel):
    document_id: str
    chunk_count: int
    stored_at: str


class ExtractRequest(BaseModel):
    run_id: str
    pdf_s3_url: str
    document_name: str | None = None


class ExtractResponse(BaseModel):
    run_id: str
    status: str
    message: str
    queue_length: int
    metadata: dict[str, Any] = Field(default_factory=dict)
