from __future__ import annotations
from typing import Any
import uuid
from qdrant_client import QdrantClient
from qdrant_client.http import models as rest

from app.core.config import settings
from app.core.logging import logger
from app.schemas import Chunk


class VectorStore:
    def __init__(self) -> None:
        if not settings.use_qdrant:
            raise ValueError("Qdrant is required for this production pipeline. Set USE_QDRANT=1.")
        logger.info("Connecting to Qdrant at %s", settings.qdrant_url)
        self.client = QdrantClient(url=str(settings.qdrant_url), api_key=settings.qdrant_api_key)
        self.collection_name = settings.qdrant_collection

    def ensure_collection(self, vector_size: int) -> None:
        logger.info("vector size %s", vector_size)
        if self.client.collection_exists(self.collection_name):
            logger.debug("Qdrant collection %s already exists", self.collection_name)
            return

        logger.info("Creating Qdrant collection %s", self.collection_name)
        self.client.recreate_collection(
            collection_name=self.collection_name,
            vectors_config=rest.VectorParams(size=vector_size, distance=rest.Distance.COSINE),
            optimizers_config=rest.OptimizersConfigDiff(default_segment_number=1),
        )

    def upsert_chunks(self, chunks: list[Chunk]) -> int:
        if not chunks:
            return 0
        vector_size = len(chunks[0].embedding or [])
        self.ensure_collection(vector_size)
        points = []
        for chunk in chunks:
            points.append(
                rest.PointStruct(
                    id=str(uuid.uuid4()),
                    vector=chunk.embedding,
                    payload={
                        "document_id": chunk.document_id,
                        "page_number": chunk.page_number,
                        "original_text": chunk.original_text,
                        "english_text": chunk.english_text,
                        "language": chunk.language,
                        "content_type": chunk.content_type,
                        "source": chunk.source,
                        "metadata": chunk.metadata,
                    },
                )
            )
        logger.info("Upserting %d chunks into %s", len(points), self.collection_name)
        self.client.upsert(collection_name=self.collection_name, points=points)
        return len(points)

    def search(self, query_vector: list[float], top_k: int = 5, filter: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        qdrant_filter = None
        if filter is not None:
            qdrant_filter = rest.Filter(must=[rest.FieldCondition(key=k, match=rest.MatchValue(value=v)) for k, v in filter.items()])
        response = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            limit=top_k,
            with_payload=True,
            query_filter=qdrant_filter,
        )
        return [
            {
                "chunk_id": hit.id,
                "score": hit.score,
                **hit.payload,
            }
            for hit in response.points
        ]

    def get_document_chunks(self, document_id: str, limit: int = 100) -> list[dict[str, Any]]:
        response = self.client.scroll(
            collection_name=self.collection_name,
            limit=limit,
            with_payload=True,
            scroll_filter=rest.Filter(must=[rest.FieldCondition(key="document_id", match=rest.MatchValue(value=document_id))]),
        )
        return [
            {
                "chunk_id": hit.id,
                "score": hit.score if hasattr(hit, "score") else 0.0,
                **hit.payload,
            }
            for hit in response]
