from fastapi import APIRouter

from app.api.extract import router as extract_router
from app.api.v1.endpoints.documents import router as documents_router
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.endpoints.ingestion import router as ingestion_router
from app.api.v1.endpoints.retrieval import router as retrieval_router

api_router = APIRouter()
api_router.include_router(health_router, tags=["health"])
api_router.include_router(extract_router, tags=["extract"])
api_router.include_router(ingestion_router, tags=["ingestion"])
api_router.include_router(retrieval_router, tags=["retrieval"])
api_router.include_router(documents_router, tags=["documents"])
