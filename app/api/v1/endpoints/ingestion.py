from __future__ import annotations

import os
import uuid
from tempfile import TemporaryDirectory

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.dependencies.services import get_container
from app.schemas import IngestResponse

router = APIRouter()


@router.post("/ingest", response_model=IngestResponse)
async def ingest_pdf(
    file: UploadFile = File(...),
    document_id: str = Form(default_factory=lambda: str(uuid.uuid4())),
) -> IngestResponse:
    if file.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(status_code=415, detail="PDF file required")

    container = get_container()
    with TemporaryDirectory() as temp_dir:
        input_path = os.path.join(temp_dir, file.filename)
        contents = await file.read()
        with open(input_path, "wb") as handle:
            handle.write(contents)
        return await container.ingestor.ingest_pdf(input_path, document_id)
