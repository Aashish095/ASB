from __future__ import annotations

from contextlib import asynccontextmanager
import secrets

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.logging import logger
from app.db.database import close_db, init_db
from app.dependencies.services import get_container


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    container = get_container()
    container.initialize()
    try:
        yield
    finally:
        await close_db()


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

    # @app.middleware("http")
    # async def api_key_middleware(request: Request, call_next):
    #     if request.url.path.startswith("/api/"):
    #         supplied_key = request.headers.get("X-API-Key")
    #         if not supplied_key:
    #             return JSONResponse(
    #                 status_code=401,
    #                 content={"detail": "Missing X-API-Key header"},
    #             )

    #         allowed_keys = settings.allowed_api_keys
    #         is_valid = any(
    #             secrets.compare_digest(supplied_key, allowed_key)
    #             for allowed_key in allowed_keys
    #         )
    #         if not is_valid:
    #             logger.warning("Rejected request with invalid API key for %s", request.url.path)
    #             return JSONResponse(
    #                 status_code=403,
    #                 content={"detail": "Invalid X-API-Key header"},
    #             )

    #     return await call_next(request)

    from app.api.router import api_router

    app.include_router(api_router, prefix="/api")
    return app
