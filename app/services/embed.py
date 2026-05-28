from __future__ import annotations
import numpy as np
from sentence_transformers import SentenceTransformer

from app.core.config import settings
from app.core.logging import logger


class Embedder:
    def __init__(self) -> None:
        logger.info("Loading embedding model %s", settings.embedding_model_name)
        self.model = SentenceTransformer(settings.embedding_model_name)

    def embed(self, texts: list[str]) -> np.ndarray:
        clean_texts = [text or "" for text in texts]
        embeddings = self.model.encode(clean_texts, show_progress_bar=False, convert_to_numpy=True, normalize_embeddings=True)
        return embeddings
