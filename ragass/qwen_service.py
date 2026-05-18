from __future__ import annotations

import json
import re
from typing import Any

import torch

from .config import settings
from .logger import logger

SYSTEM_PROMPT = """You are a government scheme parser.

Rules:

* Output ONLY valid JSON
* Extract ONLY explicitly mentioned fields
* Do NOT infer missing conditions
* Do NOT hallucinate fields
* Do NOT add assumptions
* If a condition is absent, do not generate it
* Do not explain
* Do not write natural language
* Do not add markdown
* Do not add comments"""


class QwenInferenceService:
    def __init__(self) -> None:
        self.model_path = settings.qwen_model_path
        self.max_new_tokens = settings.qwen_max_new_tokens
        self.device = self._detect_device()
        self.dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.model = None
        self.processor = None
        self.load_error: str | None = None

    def load(self) -> None:
        if self.model is not None and self.processor is not None:
            return

        logger.info("Loading local Qwen model from %s on %s", self.model_path, self.device)
        load_error: Exception | None = None

        try:
            from transformers import Qwen3VLForConditionalGeneration, Qwen3VLProcessor

            self.processor = Qwen3VLProcessor.from_pretrained(self.model_path, local_files_only=True)
            self.model = Qwen3VLForConditionalGeneration.from_pretrained(
                self.model_path,
                local_files_only=True,
                torch_dtype=self.dtype,
            )
        except Exception as exc:
            load_error = exc
            logger.warning("Explicit Qwen3-VL load failed, falling back to auto classes: %s", exc)

        if self.model is None or self.processor is None:
            try:
                from transformers import AutoModelForVision2Seq, AutoProcessor

                self.processor = AutoProcessor.from_pretrained(self.model_path, local_files_only=True)
                self.model = AutoModelForVision2Seq.from_pretrained(
                    self.model_path,
                    local_files_only=True,
                    torch_dtype=self.dtype,
                )
            except Exception as exc:
                self.load_error = (
                    f"Failed to load local Qwen model from '{self.model_path}'. Last error: {exc}"
                )
                raise RuntimeError(
                    f"Failed to load local Qwen model from '{self.model_path}'. Last error: {exc}"
                ) from load_error or exc

        self.model.to(self.device)
        self.model.eval()
        self.load_error = None
        logger.info("Local Qwen model loaded successfully")

    def infer_extracted_json(self, query: str, extracted_text: str) -> dict[str, Any]:
        if not extracted_text.strip():
            raise ValueError("Empty extracted text")
        if self.model is None or self.processor is None:
            detail = self.load_error or "Qwen model is not loaded"
            raise RuntimeError(detail)

        prompt = self._build_user_prompt(query=query, extracted_text=extracted_text)
        raw_output = self._generate(prompt)

        try:
            return self._parse_json_output(raw_output)
        except ValueError as first_error:
            logger.warning("Initial model output was not valid JSON, retrying once: %s", first_error)
            repair_prompt = self._build_repair_prompt(raw_output)
            repaired_output = self._generate(repair_prompt)
            return self._parse_json_output(repaired_output)

    def _generate(self, user_prompt: str) -> str:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

        text = self.processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = self.processor(text=[text], return_tensors="pt")
        inputs = {key: value.to(self.device) for key, value in inputs.items()}

        with torch.inference_mode():
            generated = self.model.generate(**inputs, max_new_tokens=self.max_new_tokens)

        prompt_length = inputs["input_ids"].shape[1]
        generated_ids = generated[:, prompt_length:]
        output = self.processor.batch_decode(generated_ids, skip_special_tokens=True)[0]
        return output.strip()

    def _parse_json_output(self, output: str) -> dict[str, Any]:
        if not output.strip():
            raise ValueError("Model returned empty output")

        candidates = [output.strip()]
        extracted = _extract_json_block(output)
        if extracted and extracted not in candidates:
            candidates.append(extracted)

        for candidate in candidates:
            cleaned = _cleanup_json(candidate)
            try:
                parsed = json.loads(cleaned)
                if not isinstance(parsed, dict):
                    raise ValueError("Model output JSON must be an object")
                return parsed
            except Exception:
                continue

        raise ValueError("Unable to parse model output as JSON")

    def _build_user_prompt(self, query: str, extracted_text: str) -> str:
        return (
            "Extract scheme eligibility details from the provided text.\n"
            "Return a JSON object with keys: schemeName, fields, rules, documentsRequired, description.\n"
            "Use only explicitly stated information.\n\n"
            f"User query:\n{query.strip()}\n\n"
            f"Extracted text:\n{extracted_text.strip()}"
        )

    def _build_repair_prompt(self, invalid_output: str) -> str:
        return (
            "Rewrite the following content as a single valid JSON object only.\n"
            "Keep only explicitly stated fields.\n\n"
            f"{invalid_output}"
        )

    @staticmethod
    def _detect_device() -> str:
        return "cuda" if torch.cuda.is_available() else "cpu"


def _extract_json_block(output: str) -> str | None:
    start = output.find("{")
    end = output.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    return output[start : end + 1]


def _cleanup_json(candidate: str) -> str:
    cleaned = candidate.strip()
    cleaned = re.sub(r"^```json\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^```\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)
    return cleaned.strip()
