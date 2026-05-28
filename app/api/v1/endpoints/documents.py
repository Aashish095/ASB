from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.dependencies.services import get_container

router = APIRouter()


@router.get("/document/{document_id}")
async def get_document(document_id: str) -> JSONResponse:
    results = get_container().vector_store.get_document_chunks(document_id)
    return JSONResponse(content={"document_id": document_id, "chunks": results})
