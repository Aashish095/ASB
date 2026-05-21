from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    qdrant_url: HttpUrl = Field("http://localhost:6333", env="QDRANT_URL")
    qdrant_api_key: str | None = Field(None, env="QDRANT_API_KEY")
    qdrant_collection: str = Field("rag_documents", env="QDRANT_COLLECTION")
    use_qdrant: bool = Field(True, env="USE_QDRANT")
    use_chroma: bool = Field(False, env="USE_CHROMA")
    embedding_model_name: str = Field("sentence-transformers/paraphrase-multilingual-mpnet-base-v2", env="EMBEDDING_MODEL")
    translation_model_name: str = Field("Helsinki-NLP/opus-mt-hi-en", env="TRANSLATION_MODEL")
    ocr_language: str = Field("hi,en", env="OCR_LANGUAGE")
    ocr_backend: str = Field("auto", env="OCR_BACKEND")
    ocr_use_gpu: bool = Field(False, env="OCR_USE_GPU")
    chunk_size: int = Field(1100, env="CHUNK_SIZE")
    chunk_overlap: int = Field(200, env="CHUNK_OVERLAP")
    dedup_similarity_threshold: float = Field(0.92, env="DEDUP_SIMILARITY_THRESHOLD")
    max_search_results: int = Field(12, env="MAX_SEARCH_RESULTS")
    log_level: str = Field("INFO", env="LOG_LEVEL")
    max_translate_length: int = Field(1024, env="MAX_TRANSLATE_LENGTH")
    page_image_dpi: int = Field(200, env="PAGE_IMAGE_DPI")
    qwen_model_path: str = Field("../qwen2.5-3b-scheme-extract", env="QWEN_MODEL_PATH")
    qwen_summary_model_path: str = Field("../qwen2.5-3b-scheme-extract", env="QWEN_SUMMARY_MODEL_PATH")
    qwen_max_new_tokens: int = Field(768, env="QWEN_MAX_NEW_TOKENS")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
