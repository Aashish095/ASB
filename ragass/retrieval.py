from __future__ import annotations
from typing import Any

from .embed import Embedder
from .qwen_service import QwenInferenceService
from .scheme_builder import transform_extracted_json
from .schemas import QueryRequest, QueryResultItem, QueryResponse, QueryToBuilderResponse
from .vector_store import VectorStore
from .logger import logger


class Retriever:
    def __init__(self, vector_store: VectorStore, embedder: Embedder, qwen_service: QwenInferenceService) -> None:
        self.store = vector_store
        self.embedder = embedder
        self.qwen_service = qwen_service

    def queryToBuilderJson(self, request: QueryRequest) -> QueryToBuilderResponse:
        logger.info("Running retrieval for query: %s", request.query)
        try:
            query_vector = self.embedder.embed([request.query])[0].tolist()
            filter_payload = request.metadata_filter or {}
            raw_hits = self.store.search(query_vector=query_vector, top_k=request.top_k, filter=filter_payload)
            extracted_text = self._build_extracted_text(raw_hits)

            if not extracted_text.strip():
                logger.warning("Query returned no extracted text for query=%s", request.query)
                return QueryToBuilderResponse(success=False, error="No extracted text found for the query")

            logger.info(
                "Sending retrieved text to Qwen model for query=%s hit_count=%d context_chars=%d",
                request.query,
                len(raw_hits),
                len(extracted_text),
            )
            extracted_json = self.qwen_service.infer_extracted_json(request.query, extracted_text)
            scheme_builder_json = transform_extracted_json(extracted_json)
            return QueryToBuilderResponse(success=True, scheme_builder_json=scheme_builder_json)
        except ValueError as exc:
            logger.exception("Query pipeline validation/parser failure for query=%s", request.query)
            return QueryToBuilderResponse(success=False, error=str(exc))
        except Exception as exc:
            logger.exception("Query pipeline failed for query=%s", request.query)
            return QueryToBuilderResponse(success=False, error=f"Query pipeline failed: {exc}")

    def _build_extracted_text(self, raw_hits: list[dict[str, Any]]) -> str:
        chunks: list[str] = []
        for hit in raw_hits:
            text = hit.get("original_text") or hit.get("english_text") or ""
            text = text.strip()
            if not text:
                continue
            page_number = hit.get("page_number", 0)
            chunks.append(f"[page {page_number}] {text}")
        return "\n\n".join(chunks)

    def query(self, request: QueryRequest) -> QueryResponse:
        logger.info("Running retrieval for query: %s", request.query)
        query_vector = self.embedder.embed([request.query])[0].tolist()
        filter_payload = request.metadata_filter or {}
        raw_hits = self.store.search(query_vector=query_vector, top_k=request.top_k, filter=filter_payload)
        results = [
            QueryResultItem(
                chunk_id=hit["chunk_id"],
                document_id=hit["document_id"],
                page_number=hit.get("page_number", 0),
                english_text=hit.get("english_text", ""),
                original_text=hit.get("original_text", ""),
                language=hit.get("language", ""),
                content_type=hit.get("content_type", ""),
                source=hit.get("source", ""),
                score=hit.get("score", 0.0),
                metadata=hit.get("metadata", {}),
            )
            for hit in raw_hits
        ]
        return QueryResponse(query=request.query, results=results)
