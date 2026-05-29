from __future__ import annotations

from typing import TYPE_CHECKING

import torch

from app.core.config import settings
from app.core.logging import logger

if TYPE_CHECKING:
    from app.services.qwen_service import QwenInferenceService


class QwenEligibilityRefinementService:
    def __init__(self, shared_service: "QwenInferenceService | None" = None) -> None:
        self.model_path = settings.qwen_summary_model_path
        self.max_new_tokens = settings.qwen_max_new_tokens
        self.device = self._detect_device()
        self.dtype = self._detect_dtype()
        self.shared_service = shared_service
        self.model = None
        self.tokenizer = None
        self.load_error: str | None = None

    @staticmethod
    def _detect_device() -> str:
        if torch.cuda.is_available():
            return "cuda"
        if torch.backends.mps.is_available():
            return "mps"
        return "cpu"

    def _detect_dtype(self) -> torch.dtype:
        if self.device in {"cuda", "mps"}:
            return torch.float16
        return torch.float32

    def _ensure_loaded(self) -> None:
        """Lazy-load model on first use."""
        if self.shared_service is not None:
            self._ensure_shared_service_loaded()
            if self.shared_service.model is not None and self.shared_service.tokenizer is not None:
                self.model = self.shared_service.model
                self.tokenizer = self.shared_service.tokenizer
                self.load_error = self.shared_service.load_error
                return

        if self.model is not None and self.tokenizer is not None:
            return
        self._load_model()

    def _ensure_shared_service_loaded(self) -> None:
        """Reuse the already-configured Qwen inference service when available."""
        if self.shared_service is None:
            return
        if self.shared_service.model is not None and self.shared_service.tokenizer is not None:
            return

        logger.info("Eligibility refinement reusing shared Qwen service and loading it on demand")
        self.shared_service.load()

    def _load_model(self) -> None:
        """Load the shared local Qwen text model used by the pipeline."""
        logger.info("Loading eligibility refinement model from %s on %s", self.model_path, self.device)

        try:
            from transformers import AutoModelForCausalLM, AutoTokenizer

            self.tokenizer = AutoTokenizer.from_pretrained(
                self.model_path,
                local_files_only=True,
                fix_mistral_regex=True
            )
            self.model = AutoModelForCausalLM.from_pretrained(
                self.model_path,
                local_files_only=True,
                dtype=self.dtype,
            )
        except Exception as exc:
            self.load_error = (
                f"Failed to load eligibility refinement model from '{self.model_path}'. "
                f"Last error: {exc}"
            )
            logger.error(self.load_error)
            raise RuntimeError(self.load_error) from exc

        self.model.to(self.device)
        self.model.eval()
        self.load_error = None
        logger.info("Eligibility refinement text model loaded successfully")

    def refine_eligibility(self, chunks: list[str], query: str) -> str:
        """
        Orchestrate three-pass refinement pipeline.

        Args:
            chunks: List of text chunks from RAG pipeline
            query: Original user query for context

        Returns:
            Consolidated eligibility summary as natural language string
        """
        if not chunks:
            return ""

        if not query.strip():
            query = "Extract scheme eligibility details from the provided text and only extract eligibility in one line"

        self._ensure_loaded()

        pass_1_summaries = self._pass_1_summarize_chunks(chunks)
        pass_2_synthesis = self._pass_2_synthesize(pass_1_summaries, query)
        pass_3_final = self._pass_3_polish(pass_2_synthesis, query)

        return pass_3_final

    def _pass_1_summarize_chunks(self, chunks: list[str]) -> list[str]:
        """Generate individual eligibility summaries for each chunk."""
        summaries: list[str] = []

        for i, chunk in enumerate(chunks):
            if not chunk.strip():
                summaries.append("")
                continue

            truncated_chunk = self._truncate_to_max_tokens(chunk)
            prompt = (
                "Summarize the eligibility requirements from this text in one concise line.\n\n"
                f"{truncated_chunk}"
            )
            try:
                summary = self._call_model(prompt)
                summaries.append(summary)
                logger.debug("Pass 1 chunk %d summary: %s...", i, summary[:100])
            except Exception as exc:
                logger.warning("Pass 1 failed for chunk %d: %s", i, exc)
                summaries.append("")

        return summaries

    def _truncate_to_max_tokens(self, text: str) -> str:
        """Truncate text to approximately max_new_tokens to avoid overflow."""
        max_chars = self.max_new_tokens * 4
        if len(text) > max_chars:
            return text[:max_chars]
        return text

    def _pass_2_synthesize(self, summaries: list[str], query: str) -> str:
        """Synthesize individual summaries into consolidated version."""
        non_empty_summaries = [summary.strip() for summary in summaries if summary.strip()]
        if not non_empty_summaries:
            return ""

        summaries_text = "\n".join(f"- {summary}" for summary in non_empty_summaries)
        prompt = (
            "Given these eligibility summaries:\n"
            f"{summaries_text}\n\n"
            f"Original query: {query}\n\n"
            "Synthesize them into one consolidated eligibility statement. "
            "Keep only explicitly stated requirements and avoid repetition."
        )

        try:
            result = self._call_model(prompt).strip()
            if result:
                logger.debug("Pass 2 synthesis result: %s...", result[:100])
                return result
            logger.warning("Pass 2 synthesis returned empty output, falling back to joined summaries")
        except Exception as exc:
            logger.warning("Pass 2 synthesis failed: %s", exc)

        return " ".join(non_empty_summaries)

    def _pass_3_polish(self, consolidated: str, query: str) -> str:
        """Final polish of consolidated summary."""
        consolidated = consolidated.strip()
        if not consolidated:
            return ""

        prompt = (
            "Review and clean up this eligibility summary for clarity and accuracy.\n"
            "Return only the cleaned summary with no explanation.\n\n"
            f"Eligibility summary:\n{consolidated}\n\n"
            f"Query context: {query}"
        )

        try:
            result = self._call_model(prompt).strip()
            if result:
                logger.debug("Pass 3 polish result: %s...", result[:100])
                return result
            logger.warning("Pass 3 polish returned empty output, using consolidated summary")
        except Exception as exc:
            logger.warning("Pass 3 polish failed: %s, returning consolidated as-is", exc)

        return consolidated

    def _call_model(self, prompt: str) -> str:
        """Low-level model inference wrapper."""
        if self.model is None or self.tokenizer is None:
            raise RuntimeError(f"Model not loaded. Load error: {self.load_error}")

        logger.debug("Calling eligibility refinement model with prompt length: %d", len(prompt))

        messages = [{"role": "user", "content": prompt}]
        text = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = self.tokenizer(text, return_tensors="pt")
        inputs = {key: value.to(self.device) for key, value in inputs.items()}

        with torch.inference_mode():
            generated = self.model.generate(
                **inputs,
                max_new_tokens=self.max_new_tokens,
                temperature=0,
                do_sample=False,
                top_k=None,
                top_p=1.0
            )

        prompt_length = inputs["input_ids"].shape[1]
        generated_ids = generated[:, prompt_length:]
        output = self.tokenizer.batch_decode(generated_ids, skip_special_tokens=True)[0]
        return output.strip()
