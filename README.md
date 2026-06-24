# RAGAss Production-Grade Pipeline

This repository now includes a modular, production-ready pipeline for Indian government scheme PDFs with mixed layouts, scanned pages, Hindi + English content, table extraction, translation, deduplication, semantic chunking, and Qdrant-backed RAG retrieval.

## Folder structure

- `app/`
  - `main.py` — FastAPI application module
  - `api/`
    - `router.py` — central API router registration
    - `v1/endpoints/` — versioned endpoint modules
  - `core/`
    - `application.py` — app factory and lifespan setup
    - `config.py` — environment-driven settings
    - `logging.py` — shared logger configuration
  - `dependencies/`
    - `services.py` — singleton service container wiring
  - `schemas/`
    - `rag.py` — shared pipeline entities
    - `ingestion.py` — ingestion response models
    - `query.py` — retrieval request and response models
  - `services/`
    - `pdf_processor.py` — digital text extraction, table parsing, image OCR, scanned page OCR
    - `translate.py` — offline Hindi to English translation via Transformers
    - `chunking.py` — semantic chunking with overlap and section preservation
    - `embed.py` — sentence-transformer based embeddings
    - `vector_store.py` — Qdrant storage wrapper with metadata support
    - `retrieval.py` — semantic retrieval and builder conversion logic
    - `ingest.py` — ingestion orchestration and deduplication
- `ragass/` — compatibility layer for older imports during migration
- `main.py` — local runner for `app.main:app`
- `notebook/production_rag_pipeline.ipynb` — example notebook for ingestion and query

## Key features

- Detects selectable text vs scanned/image-based pages
- Uses `pdfplumber` / `PyMuPDF` for text and table extraction
- Uses `PaddleOCR` with Hindi + English OCR support
- Translates non-English content to English and preserves original text
- Deduplicates semantically equivalent Hindi-English content
- Creates 1000–1200 character chunks with 150–200 character overlap
- Stores rich metadata for each chunk in Qdrant
- Supports section-aware retrieval and metadata filtering
- Exposes production API endpoints via FastAPI

## Example API endpoints

- `POST /ingest` — ingest a PDF file and create vector chunks
- `POST /query` — semantic retrieval with optional metadata filters
- `GET /document/{document_id}` — list stored chunks for a document
- `GET /health` — health check

## Running locally

1. Create and activate the Python environment
2. Install dependencies from `requirements.txt`
3. Run `python main.py`
4. Ingest with `POST /ingest` and query with `POST /query`

## Running with Docker

1. Copy the repository to your server.
2. Edit `.env.docker` and replace default values such as `API_KEYS`, database password, and AWS credentials.
3. Keep the local Qwen model at `./Qwen2.5-3B-Instruct`, or update the bind mount and `QWEN_MODEL_PATH` in `docker-compose.yml` / `.env.docker`.
4. Build and start the stack:

```bash
docker compose up -d --build
```

The API is exposed on `http://localhost:8000`, with health check at `http://localhost:8000/api/health`.

Useful commands:

```bash
docker compose logs -f api
docker compose logs -f worker
docker compose down
```

## Recommended optimizations

- Use a GPU-equipped `paddlepaddle-gpu` build for OCR acceleration when using PaddleOCR
- Install the Tesseract OCR engine on your machine for the Python 3.14 `pytesseract` fallback
- Use Tesseract (`pytesseract`) as a Python 3.14-compatible fallback when PaddleOCR is unavailable
- Use Qdrant on a dedicated host or cluster for vector persistence
- Cache translation and embedding models between requests
- Configure `CHUNK_SIZE`, `CHUNK_OVERLAP`, `OCR_BACKEND`, and `DEDUP_SIMILARITY_THRESHOLD` via `.env`
