from app.api.v1.endpoints.documents import router as documents_router
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.endpoints.ingestion import router as ingestion_router
from app.api.v1.endpoints.retrieval import router as retrieval_router

__all__ = [
    "documents_router",
    "health_router",
    "ingestion_router",
    "retrieval_router",
]
