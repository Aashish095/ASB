from __future__ import annotations
import io
import shutil
from typing import Iterable

import fitz
import numpy as np
import pdfplumber
from PIL import Image

from app.core.config import settings
from app.core.logging import logger
from app.schemas import PdfContentItem
from app.services.translate import Translator
from app.services.utils import guess_language, normalize_text

try:
    from paddleocr import PaddleOCR
except ImportError:  # pragma: no cover
    PaddleOCR = None

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None

if pytesseract is not None:
    tesseract_cmd = shutil.which("tesseract")
    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

class PdfProcessor:
    def __init__(self) -> None:
        self.translator = Translator()
        self.ocr_language_list = [
            lang.strip().lower()
            for lang in settings.ocr_language.replace(";", ",").split(",")
            if lang.strip()
        ]
        self.ocr_backend = settings.ocr_backend.lower()
        self.tesseract_lang = self._build_tesseract_lang()
        self.ocr = self._build_ocr_engine()

    def _build_tesseract_lang(self) -> str:
        language_map = {
            "en": "eng",
            "eng": "eng",
            "hi": "hin",
            "hin": "hin",
        }
        langs = [language_map[lang] for lang in self.ocr_language_list if lang in language_map]
        return "+".join(dict.fromkeys(langs)) or "eng"

    def _build_ocr_engine(self):
        paddle_language = self.ocr_language_list[0] if len(self.ocr_language_list) == 1 else None
        if self.ocr_backend in {"paddle", "auto"} and PaddleOCR is not None and paddle_language is not None:
            logger.info("Using PaddleOCR backend for OCR")
            return PaddleOCR(
                lang=paddle_language,
                use_angle_cls=True,
                enable_mkldnn=False,
                use_gpu=settings.ocr_use_gpu,
                show_log=False,
            )

        if self.ocr_backend in {"tesseract", "auto"} and pytesseract is not None:
            logger.info("Using Tesseract backend for OCR with languages: %s", self.tesseract_lang)
            return "tesseract"

        if self.ocr_backend == "paddle" and paddle_language is None:
            raise RuntimeError(
                "PaddleOCR supports one configured language at a time. "
                "Set OCR_LANGUAGE to a single language such as 'en', or use OCR_BACKEND=tesseract for mixed Hindi+English OCR."
            )

        raise RuntimeError(
            "No OCR backend available. Install paddleocr/paddlepaddle for Python<=3.12, or install pytesseract and Tesseract OCR."
        )

    def extract_from_pdf(self, file_path: str, document_id: str) -> list[PdfContentItem]:
        items: list[PdfContentItem] = []
        logger.info("Opening PDF %s", file_path)
        ### PyMuPDF (fitz) -> fast text/images , pdfplumber -> tables
        with fitz.open(file_path) as fitz_doc, pdfplumber.open(file_path) as pdf_doc:
            for page_number, fitz_page in enumerate(fitz_doc, start=1): ## Processes each PDF page.
                logger.debug("Processing page %d", page_number)
                text = fitz_page.get_text("text") or ""
                page = pdf_doc.pages[page_number - 1]

                if self._has_selectable_text(text): ## Detect Text PDF vs Scanned PDF
                    """
                    If enough text exists:
                        → treat as digital PDF
                    Else:
                        → likely scanned PDF
                    """
                    items.extend(self._extract_text_blocks(text, document_id, page_number))
                    items.extend(self._extract_tables(page, document_id, page_number))
                else:
                    logger.debug("Page %d appears scanned or image-heavy", page_number)

                if self._page_contains_images(fitz_page):
                    items.extend(self._extract_images(fitz_page, document_id, page_number))

                if not self._has_selectable_text(text) or self._likely_scanned_page(text, page):
                    items.extend(self._extract_scanned_page(fitz_page, document_id, page_number))
        return items

    def _extract_text_blocks(self, text: str, document_id: str, page_number: int) -> list[PdfContentItem]:
        normalized = normalize_text(text)
        if not normalized:
            return []
        language = guess_language(normalized)
        english_text = normalized if language == "en" else self.translator.translate_text(normalized)
        return [
            PdfContentItem(
                document_id=document_id,
                page_number=page_number,
                original_text=normalized,
                english_text=english_text,
                language=language,
                content_type="text",
                source="text",
                metadata={"page_type": "digital_text"},
            )
        ]

    def _extract_tables(self, page: pdfplumber.page.Page, document_id: str, page_number: int) -> list[PdfContentItem]:
        items: list[PdfContentItem] = []
        tables = page.extract_tables()
        for table_index, table in enumerate(tables, start=1):
            rows = [" | ".join(cell or "" for cell in row) for row in table]
            table_text = normalize_text("\n".join(rows))
            if not table_text:
                continue
            language = guess_language(table_text)
            english_text = table_text if language == "en" else self.translator.translate_text(table_text)
            items.append(
                PdfContentItem(
                    document_id=document_id,
                    page_number=page_number,
                    original_text=table_text,
                    english_text=english_text,
                    language=language,
                    content_type="table",
                    source="table",
                    metadata={"table_index": table_index},
                )
            )
        return items

    def _extract_images(self, fitz_page: fitz.Page, document_id: str, page_number: int) -> list[PdfContentItem]:
        items: list[PdfContentItem] = []
        image_list = fitz_page.get_images(full=True)
        if not image_list:
            return []

        for image_index, image in enumerate(image_list, start=1):
            # xref = internal PDF image identifier. think as a image ID inside PDF
            xref = image[0]
            # Loads actual image data. Pixmap contains: -> pixels, width, height, channels
            pix = fitz.Pixmap(fitz_page.parent, xref)

            if pix.n < 4: # pix.n = number of channels -> Channels	Meaning 1->grayscale, 3 -> RGB, 4-> RGBA
                mode = "RGB"
            else:
                pix = fitz.Pixmap(fitz.csRGB, pix) # Converts image to standard RGB.
                mode = "RGB"
            # Converts raw pixels into PIL image. usefull for OCR, preprocessing, enhancement
            pil_image = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
            text = self._ocr_image(pil_image)
            if not text.strip():
                continue
            language = guess_language(text)
            english_text = text if language == "en" else self.translator.translate_text(text)
            items.append(
                PdfContentItem(
                    document_id=document_id,
                    page_number=page_number,
                    original_text=text,
                    english_text=english_text,
                    language=language,
                    content_type="image",
                    source="image",
                    metadata={"image_index": image_index},
                )
            )
        return items

    def _extract_scanned_page(self, fitz_page: fitz.Page, document_id: str, page_number: int) -> list[PdfContentItem]:
        pix = fitz_page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        pil_image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        text = self._ocr_image(pil_image)
        if not text.strip():
            return []
        language = guess_language(text)
        english_text = text if language == "en" else self.translator.translate_text(text)
        return [
            PdfContentItem(
                document_id=document_id,
                page_number=page_number,
                original_text=text,
                english_text=english_text,
                language=language,
                content_type="scanned_page",
                source="ocr",
                metadata={"page_image_dpi": settings.page_image_dpi},
            )
        ]

    def _ocr_image(self, image: Image.Image) -> str:
        # convert that into numpyarray OCR engine mainly work on Numparry
        array = np.array(image)
        if PaddleOCR is not None and isinstance(self.ocr, PaddleOCR):
            output = self.ocr.ocr(array, cls=True) # This performs OCR on image. What Does cls=True Mean? -> Enables angle classification. Useful for rotated text.
            """
            which is:OCR text only
            Ignoring:
            coordinates
            confidence scores
            """
            lines = [line[1][0] for page in output for line in page]
            # Combines all OCR lines into one text block.
            return normalize_text("\n".join(lines))

        if self.ocr == "tesseract":
            # Extracts text from image.
            text = pytesseract.image_to_string(image, lang=self.tesseract_lang)
            return normalize_text(text)

        raise RuntimeError("Unsupported OCR engine configured")

    def _page_contains_images(self, fitz_page: fitz.Page) -> bool:
        return len(fitz_page.get_images(full=True)) > 0

    def _has_selectable_text(self, text: str) -> bool:
        return len(text.strip()) > 80

    def _likely_scanned_page(self, text: str, page: pdfplumber.page.Page) -> bool:
        if len(text.strip()) < 80:
            return True
        if page.extract_text() is None:
            return True
        return False
