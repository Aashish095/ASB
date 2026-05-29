from pathlib import Path
from pydantic import Field, HttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


CONFIG_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CONFIG_DIR.parents[1]


def _resolve_model_path(value: str) -> str:
    path = Path(value).expanduser()
    candidates = [
        path,
        Path.cwd() / path,
        PROJECT_ROOT / path,
        CONFIG_DIR / path,
    ]

    for candidate in candidates:
        if candidate.exists():
            return str(candidate.resolve())

    if path.is_absolute() or value.startswith((".", "~")):
        return str((PROJECT_ROOT / path).resolve() if not path.is_absolute() else path)
    return value


class Settings(BaseSettings):
    qdrant_url: HttpUrl = Field("http://localhost:6333", alias="QDRANT_URL")
    qdrant_api_key: str | None = Field(None, alias="QDRANT_API_KEY")
    qdrant_collection: str = Field("rag_documents", alias="QDRANT_COLLECTION")
    use_qdrant: bool = Field(True, alias="USE_QDRANT")
    use_chroma: bool = Field(False, alias="USE_CHROMA")
    embedding_model_name: str = Field(
        "sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
        alias="EMBEDDING_MODEL",
    )
    translation_model_name: str = Field(
        "Helsinki-NLP/opus-mt-hi-en",
        alias="TRANSLATION_MODEL",
    )
    ocr_language: str = Field("hi,en", alias="OCR_LANGUAGE")
    ocr_backend: str = Field("auto", alias="OCR_BACKEND")
    ocr_use_gpu: bool = Field(False, alias="OCR_USE_GPU")
    chunk_size: int = Field(1100, alias="CHUNK_SIZE")
    chunk_overlap: int = Field(200, alias="CHUNK_OVERLAP")
    dedup_similarity_threshold: float = Field(0.92, alias="DEDUP_SIMILARITY_THRESHOLD")
    max_search_results: int = Field(12, alias="MAX_SEARCH_RESULTS")
    log_level: str = Field("INFO", alias="LOG_LEVEL")
    max_translate_length: int = Field(1024, alias="MAX_TRANSLATE_LENGTH")
    page_image_dpi: int = Field(200, alias="PAGE_IMAGE_DPI")
    qwen_model_path: str = Field("Qwen2.5-3B-Instruct", alias="QWEN_MODEL_PATH")
    qwen_summary_model_path: str = Field(
        "Qwen2.5-3B-Instruct",
        alias="QWEN_SUMMARY_MODEL_PATH",
    )
    qwen_max_new_tokens: int = Field(768, alias="QWEN_MAX_NEW_TOKENS")

    @field_validator("qwen_model_path", "qwen_summary_model_path")
    @classmethod
    def resolve_qwen_model_path(cls, value: str) -> str:
        return _resolve_model_path(value)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )


settings = Settings()
