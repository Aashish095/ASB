from __future__ import annotations
import logging

from transformers import AutoModelForSeq2SeqLM, AutoTokenizer, pipeline
from transformers.utils import is_sentencepiece_available

from app.core.config import settings
from app.services.utils import contains_english, contains_devanagari, normalize_text

logger = logging.getLogger("ragass.translate")


class Translator:
    def __init__(self) -> None:
        self.model_name = settings.translation_model_name
        self.tokenizer = None
        self.model = None
        self.pipe = None

        try:
            # Tokenizer converts text → tokens.
            self.tokenizer = self._load_tokenizer()
            # Loads transformer translation model. 
            # Seq2Seq means:input sentence→ output translated sentence
            self.model = AutoModelForSeq2SeqLM.from_pretrained(self.model_name)
            device = 0 if settings.ocr_use_gpu else -1 # 0 -> GPU,  -1 -> CPU 
            self.pipe = pipeline(
                "translation",
                model=self.model,
                tokenizer=self.tokenizer,
                device=device,
            )
        except Exception as exc:
            logger.warning(
                "Translation disabled for model '%s': %s. Non-English text will be kept as-is.",
                self.model_name,
                exc,
            )

    def translate_text(self, text: str) -> str:
        normalized = normalize_text(text)
        if not normalized:
            return ""
        if self._is_english_text(normalized):
            return normalized
        if self.pipe is None: # Translation Disabled Check
            return normalized
        if len(normalized) > settings.max_translate_length:
            normalized = normalized[: settings.max_translate_length]
        try:
            # Transformer generates translated text.
            output = self.pipe(normalized, max_length=settings.max_translate_length)
            return normalize_text(output[0]["translation_text"])
        except Exception as exc:
            logger.warning("Translation failed, returning raw text: %s", exc)
            return normalized

    def _is_english_text(self, text: str) -> bool:
        if contains_devanagari(text):
            return False
        return contains_english(text)

    def _load_tokenizer(self):
        # Marian-based Helsinki models depend on sentencepiece and can fail
        # under AutoTokenizer without that optional backend.
        if "Helsinki-NLP/opus-mt" in self.model_name:
            if not is_sentencepiece_available():
                raise RuntimeError(
                    "sentencepiece is required for Marian translation models. "
                    "Install it with `pip install sentencepiece`."
                )
            from transformers import MarianTokenizer

            return MarianTokenizer.from_pretrained(self.model_name)

        return AutoTokenizer.from_pretrained(self.model_name, fix_mistral_regex=True)
