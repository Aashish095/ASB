from __future__ import annotations
from typing import Any

from app.core.logging import logger
from app.schemas import QueryRequest, QueryResponse, QueryResultItem, QueryToBuilderResponse
from app.services.embed import Embedder
from app.services.qwen_eligibility_refinement import QwenEligibilityRefinementService
from app.services.qwen_service import QwenInferenceService
from app.services.scheme_builder import transform_extracted_json
from app.services.vector_store import VectorStore


class Retriever:
    def __init__(
        self,
        vector_store: VectorStore,
        embedder: Embedder,
        qwen_service: QwenInferenceService,
        eligibility_refiner: QwenEligibilityRefinementService,
    ) -> None:
        self.store = vector_store
        self.embedder = embedder
        self.qwen_service = qwen_service
        self.eligibility_refiner = eligibility_refiner

    def query_to_builder_json(self, request: QueryRequest) -> QueryToBuilderResponse:
        logger.info("Running retrieval for query: %s", request.query)
        try:
            query_vector = self.embedder.embed([request.query])[0].tolist()
            filter_payload = request.metadata_filter or {}
            raw_hits = self.store.search(query_vector=query_vector, top_k=request.top_k, filter=filter_payload)
            retrieved_chunks = self._build_refinement_chunks(raw_hits)

            refined_summary = ""
            if retrieved_chunks:
                try:
                    refined_summary = self.eligibility_refiner.refine_eligibility(retrieved_chunks, request.query)
                except Exception:
                    logger.exception("Eligibility refinement failed for query=%s", request.query)

            model_context = self._build_model_context(refined_summary, retrieved_chunks)
            logger.info(
                "Sending retrieved text to Qwen model for query=%s hit_count=%d context_chars=%d refined_chars=%d",
                request.query,
                len(raw_hits),
                len(model_context),
                len(refined_summary),
            )
            extracted_json = self.qwen_service.infer_extracted_json(request.query, model_context)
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

    def _build_refinement_chunks(self, raw_hits: list[dict[str, Any]]) -> list[str]:
        chunks: list[str] = []
        for hit in raw_hits:
            text = hit.get("original_text") or hit.get("english_text") or ""
            text = text.strip()
            if text:
                chunks.append(text)
        return chunks

    def _build_model_context(self, refined_summary: str, original_chunks: list[str]) -> str:
        refined_summary = refined_summary.strip()
        full_context = (
            "REFINED ELIGIBILITY SUMMARY:\n"
            f"{refined_summary}\n\n"
            "FULL SCHEME DETAILS:\n"
            f"{chr(10).join(original_chunks)}\n\n"
        )
        return full_context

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

    def queryToBuilderJson(self, request: QueryRequest) -> QueryToBuilderResponse:  # noqa: N802
        return self.query_to_builder_json(request)
