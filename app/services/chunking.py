from __future__ import annotations
import uuid
from typing import Iterable

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import settings
from app.schemas import Chunk, PdfContentItem
from app.services.utils import normalize_text


class Chunker:
    def __init__(self) -> None:
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
            separators=["\n\n", "\n", " ", ""],
        )

    def chunk_items(self, items: Iterable[PdfContentItem]) -> list[Chunk]:
        chunks: list[Chunk] = []
        for item in items:
            source_text = normalize_text(item.english_text or item.original_text)
            if not source_text:
                continue
            if len(source_text) <= settings.chunk_size:
                chunk_id = self._make_chunk_id(item.document_id, item.page_number)
                chunks.append(self._build_chunk(item, source_text, chunk_id))
                continue

            splits = self.splitter.split_text(source_text)
            for part_index, chunk_text in enumerate(splits, start=1):
                chunk_id = self._make_chunk_id(item.document_id, item.page_number, part_index)
                chunks.append(self._build_chunk(item, chunk_text, chunk_id))
        return chunks

    def _build_chunk(self, item: PdfContentItem, text: str, chunk_id: str) -> Chunk:
        return Chunk(
            chunk_id=chunk_id,
            document_id=item.document_id,
            page_number=item.page_number,
            original_text=item.original_text,
            english_text=text,
            language=item.language,
            content_type=item.content_type,
            source=item.source,
            metadata=item.metadata,
            embedding=None,
        )

    def _make_chunk_id(self, document_id: str, page_number: int, part_index: int = 0) -> str:
        suffix = f"-{part_index}" if part_index else ""
        return f"{document_id}-{page_number}{suffix}-{uuid.uuid4().hex[:8]}"
