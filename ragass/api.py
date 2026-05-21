from __future__ import annotations
import os
import uuid
from tempfile import TemporaryDirectory

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from .ingest import Ingestor
from .logger import logger
from .retrieval import Retriever
from .schemas import IngestResponse, QueryRequest, QueryResponse, QueryToBuilderResponse
from .vector_store import VectorStore
from .embed import Embedder
from .qwen_eligibility_refinement import QwenEligibilityRefinementService
from .qwen_service import QwenInferenceService

app = FastAPI(
    title="RAGAss Production RAG Pipeline",
    description="PDF ingestion, multilingual OCR, translation, deduplication, vector storage and retrieval API",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ingestor = Ingestor()
vector_store = VectorStore()
qwen_service = QwenInferenceService()
eligibility_refiner = QwenEligibilityRefinementService(shared_service=qwen_service)
retriever = Retriever(
    vector_store=vector_store,
    embedder=ingestor.embedder,
    qwen_service=qwen_service,
    eligibility_refiner=eligibility_refiner,
)


@app.on_event("startup")
async def startup_event() -> None:
    logger.info("Starting RAGAss API")
    vector_store.ensure_collection(vector_size=ingestor.embedder.model.get_sentence_embedding_dimension())
    try:
        qwen_service.load()
    except Exception:
        logger.exception("Failed to load Qwen model at startup")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "vector_store": "qdrant"}


@app.post("/ingest", response_model=IngestResponse)
async def ingest_pdf(file: UploadFile = File(...), document_id: str = Form(default_factory=lambda: str(uuid.uuid4()))) -> IngestResponse:
    if file.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(status_code=415, detail="PDF file required")
    with TemporaryDirectory() as temp_dir:
        input_path = os.path.join(temp_dir, file.filename)
        contents = await file.read()
        with open(input_path, "wb") as handle:
            handle.write(contents)
        response = await ingestor.ingest_pdf(input_path, document_id)
        return response


@app.post("/query", response_model=QueryResponse)
async def query(request: QueryRequest) -> QueryResponse:
    return retriever.query(request)

@app.post("/query_scheme_builder", response_model=QueryToBuilderResponse)
async def query(request: QueryRequest) -> QueryToBuilderResponse:
    return retriever.queryToBuilderJson(request)


@app.get("/document/{document_id}")
async def get_document(document_id: str) -> JSONResponse:
    results = vector_store.get_document_chunks(document_id)
    return JSONResponse(content={"document_id": document_id, "chunks": results})
