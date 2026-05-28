from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.dependencies.services import get_container


@asynccontextmanager
async def lifespan(_: FastAPI):
    container = get_container()
    container.initialize()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="RAGAss Production RAG Pipeline",
        description="PDF ingestion, multilingual OCR, translation, deduplication, vector storage and retrieval API",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    from app.api.router import api_router

    app.include_router(api_router)
    return app
