from __future__ import annotations
from typing import Any

from .embed import Embedder
from .schemas import QueryRequest, QueryResultItem, QueryResponse
from .vector_store import VectorStore
from .logger import logger


class Retriever:
    def __init__(self, vector_store: VectorStore, embedder: Embedder) -> None:
        self.store = vector_store
        self.embedder = embedder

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
