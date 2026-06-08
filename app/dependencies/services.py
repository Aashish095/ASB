from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from app.core.logging import logger

if TYPE_CHECKING:
    from app.services.ingest import Ingestor
    from app.services.qwen_eligibility_refinement import QwenEligibilityRefinementService
    from app.services.qwen_service import QwenInferenceService
    from app.services.retrieval import Retriever
    from app.services.vector_store import VectorStore


class ServiceContainer:
    def __init__(self) -> None:
        from app.services.ingest import Ingestor
        from app.services.qwen_eligibility_refinement import QwenEligibilityRefinementService
        from app.services.qwen_service import QwenInferenceService
        from app.services.retrieval import Retriever
        from app.services.vector_store import VectorStore

        self.ingestor = Ingestor()
        self.vector_store = VectorStore()
        self.qwen_service = QwenInferenceService()
        self.eligibility_refiner = QwenEligibilityRefinementService(
            shared_service=self.qwen_service,
        )
        self.retriever = Retriever(
            vector_store=self.vector_store,
            embedder=self.ingestor.embedder,
            qwen_service=self.qwen_service,
            eligibility_refiner=self.eligibility_refiner,
        )

    def initialize(self) -> None:
        logger.info("Starting RAGAss API")
        embedding_dimension = self.ingestor.embedder.model.get_embedding_dimension()
        if embedding_dimension is not None:
            self.vector_store.ensure_collection(
                vector_size=embedding_dimension,
            )
        try:
            self.qwen_service.load()
        except Exception:
            logger.exception("Failed to load Qwen model at startup")


@lru_cache
def get_container() -> ServiceContainer:
    return ServiceContainer()
