# RAGAss Production-Grade Pipeline

This repository now includes a modular, production-ready pipeline for Indian government scheme PDFs with mixed layouts, scanned pages, Hindi + English content, table extraction, translation, deduplication, semantic chunking, and Qdrant-backed RAG retrieval.

## Folder structure

- `ragass/`
  - `api.py` — FastAPI endpoints for ingestion, query, and document retrieval
  - `config.py` — environment-driven pipeline configuration
  - `logger.py` — structured logging configuration
  - `pdf_processor.py` — digital text extraction, table parsing, image OCR, scanned page OCR
  - `translate.py` — offline Hindi ➜ English translation via Transformers
  - `chunking.py` — semantic chunking with overlap and section preservation
  - `embed.py` — sentence-transformer based embeddings
  - `vector_store.py` — Qdrant storage wrapper with metadata support
  - `retrieval.py` — semantic retrieval endpoint logic
  - `ingest.py` — ingestion orchestration and deduplication
  - `schemas.py` — Pydantic models for ingestion and query APIs
- `main.py` — application entrypoint for running the FastAPI server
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

## Recommended optimizations

- Use a GPU-equipped `paddlepaddle-gpu` build for OCR acceleration when using PaddleOCR
- Install the Tesseract OCR engine on your machine for the Python 3.14 `pytesseract` fallback
- Use Tesseract (`pytesseract`) as a Python 3.14-compatible fallback when PaddleOCR is unavailable
- Use Qdrant on a dedicated host or cluster for vector persistence
- Cache translation and embedding models between requests
- Configure `CHUNK_SIZE`, `CHUNK_OVERLAP`, `OCR_BACKEND`, and `DEDUP_SIMILARITY_THRESHOLD` via `.env`
