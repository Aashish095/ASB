from fastapi import APIRouter

from app.dependencies.services import get_container
from app.schemas import QueryRequest, QueryResponse, QueryToBuilderResponse

router = APIRouter()


@router.post("/query", response_model=QueryResponse)
async def query_documents(request: QueryRequest) -> QueryResponse:
    return get_container().retriever.query(request)


@router.post("/query_scheme_builder", response_model=QueryToBuilderResponse)
async def query_scheme_builder(request: QueryRequest) -> QueryToBuilderResponse:
    return get_container().retriever.query_to_builder_json(request)
