from __future__ import annotations

import json
import re
from typing import Any

import torch

from app.core.config import settings
from app.core.logging import logger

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
        self.dtype = self._detect_dtype()
        self.model = None
        self.tokenizer = None
        self.load_error: str | None = None

    def load(self) -> None:
        if self.model is not None and self.tokenizer is not None:
            return

        logger.info("Loading local Qwen model from %s on %s", self.model_path, self.device)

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
                f"Failed to load local Qwen text model from '{self.model_path}'. Last error: {exc}"
            )
            raise RuntimeError(self.load_error) from exc

        self.model.to(self.device)
        self.model.eval()
        self.load_error = None
        logger.info("Local Qwen text model loaded successfully")

    def infer_extracted_json(self, query: str, extracted_text: str) -> dict[str, Any]:
        if not extracted_text.strip():
            raise ValueError("Empty extracted text")
        if self.model is None or self.tokenizer is None:
            detail = self.load_error or "Qwen model is not loaded"
            raise RuntimeError(detail)

        prompt = self._build_user_prompt(extracted_text=extracted_text)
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

    def _build_user_prompt(self, extracted_text: str) -> str:
        return (
            "You are an eligibility rule extractor for Indian government schemes.\n"
            "Read the scheme text and convert it into a structured JSON object.\n"
            "The output must always follow the same format regardless of the scheme type.\n\n"

            "CRITICAL EXTRACTION PRIORITY:\n"
            "1. FIRST: Extract schemeName, benefit, department, mtmTag, nationalState from the FULL SCHEME DETAILS section\n"
            "2. THEN: Extract all eligibility rules and conditions\n"
            "3. ALWAYS: Include all metadata fields even if not in refined summary\n\n"

            "OUTPUT FORMAT:\n"
            "{\n"
            "  \"schemeName\": \"<scheme name - MUST extract from full details if not in refined summary>\",\n"
            "  \"benefit\": \"<what beneficiary receives - MUST extract from full details>\",\n"
            "  \"department\": \"<government department running scheme - MUST extract from full details>\",\n"
            "  \"mtmTag\": \"<primary beneficiary group e.g. Widow, Farmer, Labour, Student>\",\n"
            "  \"nationalState\": \"<'National' if central govt scheme, 'State' if state govt scheme, null if unclear>\",\n"
            "  \"documentsRequired\": [\"<only if explicitly mentioned, else []>\"],\n"
            "  \"description\": \"<one line summary of the scheme>\",\n"
            "  \"fields\": [\"<every condition key used in rules, camelCase, no duplicates>\"],\n"
            "  \"rules\": [\"<rule objects — see instructions below>\"]\n"
            "}\n\n"

            "STEP 1 — EXTRACT SCHEME METADATA:\n"
            "Look for the scheme name anywhere in the text - it often appears at the beginning or after 'Scheme:'\n"
            "Look for benefit description - what does applicant receive?\n"
            "Look for department name - which government ministry/department runs this?\n"
            "Classify if National or State level scheme based on government authority.\n\n"

            "STEP 2 — IDENTIFY ALL CONDITIONS IN THE TEXT:\n"
            "Read the text and list every condition the applicant must satisfy.\n"
            "Each condition becomes a key-value pair in a rule object.\n"
            "Map each condition to the closest allowed key below.\n"
            "If no allowed key fits, coin a new camelCase key (max 4 words).\n\n"

            "ALLOWED CONDITION KEYS:\n"
            "  age                   → age range or comparison  e.g. '18-60' or '>=18'\n"
            "  gender                → 'male' / 'female' / 'transgender'\n"
            "  occupation            → job or profession of applicant\n"
            "  maritalStatus         → 'widow' / 'married' / 'unmarried' / 'divorced'\n"
            "  socioEconomicCategory → 'BPL' / 'APL' / 'EWS' / 'OBC' / 'SC' / 'ST'\n"
            "  residence             → state name or 'rural' / 'urban' / 'NRI'\n"
            "  disability            → type or percentage of disability\n"
            "  minDurationDays       → minimum number of days of registration/membership\n"
            "  boardRegistration     → name of board applicant must be registered under\n"
            "  rtoRegistration       → 'true' if RTO registration is required\n"
            "  drivingLicense        → license type e.g. 'CDL'\n"
            "  medicalCertificate    → 'true' if medical certificate is required\n"
            "  annualIncome          → income limit e.g. '<=200000'\n"
            "  caste                 → caste category\n"
            "  religion              → religion of applicant\n"
            "  landholding           → land size or ownership condition\n"
            "  bankAccount           → 'true' if bank account is required\n\n"

            "STEP 2 — COIN NEW KEYS FOR UNKNOWN CONDITIONS:\n"
            "If a condition does not match any allowed key:\n"
            "  - Create a camelCase key that clearly describes the condition.\n"
            "  - Max 4 words. Drop filler words (must, have, a, the, be, of).\n"
            "  - Set the value to the condition as written in the text.\n"
            "  - Also add this new key to the fields array.\n"
            "  GOOD: {\"govtSafetyTraining\": \"Must have completed government safety training\"}\n"
            "  GOOD: {\"rationCardHolder\": \"Must hold a valid ration card\"}\n"
            "  BAD:  {\"other\": \"Must have completed government safety training\"}\n\n"

            "STEP 3 — BUILD THE RULES ARRAY:\n\n"

            "AND logic → ALL conditions must be true → ONE rule object:\n"
            "  {\"age\": \"18-60\", \"occupation\": \"farmer\", \"residence\": \"Uttar Pradesh\", \"flag\": \"true\"}\n\n"

            "OR logic → ANY group qualifies → MULTIPLE rule objects:\n"
            "  {\"age\": \"18-60\", \"occupation\": \"farmer\", \"flag\": \"true\"},\n"
            "  {\"age\": \"18-60\", \"occupation\": \"fisherman\", \"flag\": \"true\"}\n\n"

            "AND + OR mixed → each OR branch is its own object containing all its AND conditions:\n"
            "  {\"age\": \"18-55\", \"gender\": \"female\", \"occupation\": \"farmer\", \"flag\": \"true\"},\n"
            "  {\"age\": \"18-55\", \"gender\": \"female\", \"occupation\": \"weaver\", \"flag\": \"true\"}\n\n"

            "Exclusion → applicant is disqualified → use exclude:true with flag:false:\n"
            "  {\"residence\": \"NRI\", \"exclude\": true, \"flag\": \"false\"}\n\n"

            "LAST ROW → always end with: {\"flag\": \"false\"}\n\n"

            "STEP 4 — BUILD THE FIELDS ARRAY:\n"
            "Collect every condition key used across ALL rule objects.\n"
            "Remove duplicates. Do NOT include: flag, exclude.\n"
            "This must match exactly the keys used in rules.\n\n"

            "STRICT RULES:\n"
            "- Extract ONLY what is explicitly written. Never assume or invent.\n"
            "- If schemeName / benefit / department is not in text → null.\n"
            "- If documentsRequired not mentioned → [].\n"
            "- Every key in rules must also be in fields.\n"
            "- Output raw JSON only. No markdown fences, no explanation.\n\n"

            "EXAMPLES:\n\n"

            "--- EXAMPLE 1: Simple AND ---\n"
            "TEXT: Widows aged 40-79 years belonging to BPL households are eligible "
            "under the Indira Gandhi National Widow Pension Scheme run by "
            "Social Justice Department Delhi.\n"
            "OUTPUT:\n"
            "{"
            "\"schemeName\":\"Indira Gandhi National Widow Pension Scheme\","
            "\"benefit\":null,"
            "\"department\":\"Social Justice Department Delhi\","
            "\"mtmTag\":\"Widow\","
            "\"nationalState\":\"State\","
            "\"documentsRequired\":[],"
            "\"description\":\"Pension scheme for BPL widows aged 40 to 79 years\","
            "\"fields\":[\"age\",\"maritalStatus\",\"socioEconomicCategory\"],"
            "\"rules\":["
            "{\"age\":\"40-79\",\"maritalStatus\":\"widow\",\"socioEconomicCategory\":\"BPL\",\"flag\":\"true\"},"
            "{\"flag\":\"false\"}"
            "]}\n\n"

            "--- EXAMPLE 2: OR logic ---\n"
            "TEXT: Unemployed youth or daily wage workers aged 18-35 are eligible "
            "under the Rojgar Sahay Yojna run by the Employment Department.\n"
            "OUTPUT:\n"
            "{"
            "\"schemeName\":\"Rojgar Sahay Yojna\","
            "\"benefit\":null,"
            "\"department\":\"Employment Department\","
            "\"mtmTag\":\"Employment\","
            "\"nationalState\":\"State\","
            "\"documentsRequired\":[],"
            "\"description\":\"Employment assistance for unemployed youth and daily wage workers aged 18 to 35\","
            "\"fields\":[\"age\",\"occupation\"],"
            "\"rules\":["
            "{\"age\":\"18-35\",\"occupation\":\"Unemployed\",\"flag\":\"true\"},"
            "{\"age\":\"18-35\",\"occupation\":\"Daily Wage Worker\",\"flag\":\"true\"},"
            "{\"flag\":\"false\"}"
            "]}\n\n"

            "--- EXAMPLE 3: AND + OR + Exclusion ---\n"
            "TEXT: Female farmers or female weavers aged 18-55 from BPL households "
            "are eligible. NRI applicants are not eligible.\n"
            "OUTPUT:\n"
            "{"
            "\"schemeName\":null,"
            "\"benefit\":null,"
            "\"department\":null,"
            "\"mtmTag\":\"Farmer\","
            "\"nationalState\":null,"
            "\"documentsRequired\":[],"
            "\"description\":\"Scheme for BPL female farmers and weavers aged 18 to 55\","
            "\"fields\":[\"age\",\"gender\",\"occupation\",\"socioEconomicCategory\",\"residence\"],"
            "\"rules\":["
            "{\"age\":\"18-55\",\"gender\":\"female\",\"occupation\":\"farmer\","
            "\"socioEconomicCategory\":\"BPL\",\"flag\":\"true\"},"
            "{\"age\":\"18-55\",\"gender\":\"female\",\"occupation\":\"weaver\","
            "\"socioEconomicCategory\":\"BPL\",\"flag\":\"true\"},"
            "{\"residence\":\"NRI\",\"exclude\":true,\"flag\":\"false\"},"
            "{\"flag\":\"false\"}"
            "]}\n\n"

            "--- EXAMPLE 4: Unknown condition → coined key ---\n"
            "TEXT: Construction workers aged 18-60 registered under the Building "
            "and Other Construction Workers Board, with annual income below 2 lakh "
            "and a valid ration card, are eligible.\n"
            "OUTPUT:\n"
            "{"
            "\"schemeName\":null,"
            "\"benefit\":null,"
            "\"department\":null,"
            "\"mtmTag\":\"Construction Worker\","
            "\"nationalState\":null,"
            "\"documentsRequired\":[],"
            "\"description\":\"Scheme for low-income registered construction workers with ration card\","
            "\"fields\":[\"age\",\"occupation\",\"boardRegistration\",\"annualIncome\",\"rationCardHolder\"],"
            "\"rules\":["
            "{\"age\":\"18-60\","
            "\"occupation\":\"Construction Worker\","
            "\"boardRegistration\":\"Building and Other Construction Workers Board\","
            "\"annualIncome\":\"<=200000\","
            "\"rationCardHolder\":\"Must hold a valid ration card\","
            "\"flag\":\"true\"},"
            "{\"flag\":\"false\"}"
            "]}\n\n"

            "Now extract from the following text:\n"
            "TEXT:\n"
            f"{extracted_text.strip()}\n\n"
            "OUTPUT:"
        )
        
    def _build_repair_prompt(self, invalid_output: str) -> str:
        return (
            "Rewrite the following content as a single valid JSON object only.\n"
            "Keep only explicitly stated fields.\n\n"
            f"{invalid_output}"
        )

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
