from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    qdrant_url: str = Field("http://localhost:6333", alias="QDRANT_URL")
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
    qwen_model_path: str = Field("../../Qwen2.5-3B-Instruct", alias="QWEN_MODEL_PATH")
    qwen_summary_model_path: str = Field(
        "../../Qwen2.5-3B-Instruct",
        alias="QWEN_SUMMARY_MODEL_PATH",
    )
    qwen_max_new_tokens: int = Field(768, alias="QWEN_MAX_NEW_TOKENS")
    api_keys: str = Field("change-me", alias="API_KEYS")
    database_url: str = Field(
        "postgresql+asyncpg://ee_user:ee_password@localhost:5432/ee_be",
        alias="DATABASE_URL",
    )
    redis_url: str = Field("redis://localhost:6379/0", alias="REDIS_URL")

    aws_access_key_id: str | None = Field(None, alias="AWS_ACCESS_KEY_ID")
    aws_secret_access_key: str | None = Field(None, alias="AWS_SECRET_ACCESS_KEY")
    aws_session_token: str | None = Field(None, alias="AWS_SESSION_TOKEN")
    aws_region: str = Field("ap-south-1", alias="AWS_REGION")
    aws_s3_endpoint_url: str | None = Field(None, alias="AWS_S3_ENDPOINT_URL")
    aws_storage_pdf_bucket_name: str | None = Field(None, alias="AWS_STORAGE_PDF_BUCKET_NAME")

    @property
    def allowed_api_keys(self) -> set[str]:
        return {key.strip() for key in self.api_keys.split(",") if key.strip()}

    @property
    def callback_api_key(self) -> str:
        return next((key.strip() for key in self.api_keys.split(",") if key.strip()), "")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )


settings = Settings() # pyright: ignore[reportCallIssue]
