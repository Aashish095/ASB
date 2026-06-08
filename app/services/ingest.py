from __future__ import annotations
import asyncio
from datetime import datetime, timezone
from typing import List

from app.core.config import settings
from app.core.logging import logger
from app.schemas import Chunk, IngestResponse
from app.services.chunking import Chunker
from app.services.embed import Embedder
from app.services.pdf_processor import PdfProcessor
from app.services.vector_store import VectorStore


class Ingestor:
    def __init__(self) -> None:
        self.pdf_processor = PdfProcessor()
        self.chunker = Chunker()
        self.embedder = Embedder()
        self.vector_store = VectorStore()

    async def ingest_pdf(self, file_path: str, document_id: str) -> IngestResponse:
        items = await asyncio.to_thread(self.pdf_processor.extract_from_pdf, file_path, document_id)
        logger.info("Extracted %d content items", len(items))

        chunks = await asyncio.to_thread(self.chunker.chunk_items, items)
        logger.info("Created %d candidate chunks before deduplication", len(chunks))

        chunks = await asyncio.to_thread(self._semantic_deduplicate, chunks)
        logger.info("Retained %d chunks after deduplication", len(chunks))

        embeddings = await asyncio.to_thread(self.embedder.embed, [chunk.english_text for chunk in chunks])
        for chunk, embedding in zip(chunks, embeddings):
            chunk.embedding = embedding.tolist()

        stored_count = await asyncio.to_thread(self.vector_store.upsert_chunks, chunks)
        return IngestResponse(
            document_id=document_id,
            chunk_count=stored_count,
            stored_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        )

    def _deduplicate_chunks(self, chunks: List[Chunk]) -> List[Chunk]:
        unique: List[Chunk] = []
        seen_embeddings: list = []
        for chunk in chunks:
            vector = chunk.embedding
            if vector is not None:
                seen_embeddings.append(vector)
            unique.append(chunk)
        return self._semantic_deduplicate(unique)

    def _semantic_deduplicate(self, chunks: List[Chunk]) -> List[Chunk]:
        if not chunks:
            return []
        # Converts all chunks into semantic vectors.
        # Chunk: "Applicant must be above 18 years" Embedding:[0.12, -0.55, 0.91, ...]
        embeddings = self.embedder.embed([chunk.english_text for chunk in chunks])
        keep: list[Chunk] = []
        kept_embeddings = []

        for chunk, emb in zip(chunks, embeddings):
            # For current chunk:compare with ALL previously kept chunks
            # If similar enough:skip it
            # Else:keep it
            
            if any(self._is_duplicate(emb, existing) for existing in kept_embeddings):
                continue
            keep.append(chunk)
            kept_embeddings.append(emb)

        return keep

    @staticmethod
    def _is_duplicate(emb_a: list[float], emb_b: list[float]) -> bool:
        """ Example
            Suppose:
            Chunk 1:"Applicant age must be 18"
            Chunk 2:"Age should be above 18"
            Chunk 3:"Documents required"
            Process
            Chunk 1
            no previous chunks
            KEEP
            Chunk 2
            Compare with Chunk 1 embedding.
            Similarity:0.96
            Threshold:0.95
            Result:duplicate
            SKIP
            Chunk 3
            Similarity:0.42
            Result:KEEP
        """
        import numpy as np

        a = np.asarray(emb_a, dtype=float)
        b = np.asarray(emb_b, dtype=float)
        similarity = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))
        #If similarity ≥ 0.95:duplicate Else:unique
        return similarity >= settings.dedup_similarity_threshold
