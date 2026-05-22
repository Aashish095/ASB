from __future__ import annotations

import json
import re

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
            generated = self.model.generate(**inputs, max_new_tokens=self.max_new_tokens)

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
            "Read the eligibility text carefully and convert it into a structured JSON object.\n\n"

            "OUTPUT FORMAT:\n"
            "{\n"
            "  \"schemeName\": \"<extracted from text or null>\",\n"
            "  \"benefit\": \"<extracted from text or null>\",\n"
            "  \"department\": \"<extracted from text or null>\",\n"
            "  \"mtmTag\": \"<primary beneficiary group e.g. Widow, Farmer, Labour>\",\n"
            "  \"documentsRequired\": [\"<only if explicitly mentioned, else []>\"],\n"
            "  \"description\": \"<one line summary of the scheme>\",\n"
            "  \"rules\": [ <rule objects> ]\n"
            "}\n\n"

            "RULES ARRAY — HOW TO BUILD IT:\n\n"

            "AND logic (applicant must meet ALL conditions) → put all in ONE object:\n"
            "  {\"age\":\"18-50\", \"occupation\":\"farmer\", \"flag\":\"true\"}\n\n"

            "OR logic (applicant can belong to ANY group) → use MULTIPLE objects:\n"
            "  {\"age\":\"18-50\", \"occupation\":\"farmer\", \"flag\":\"true\"},\n"
            "  {\"age\":\"18-50\", \"occupation\":\"fisherman\", \"flag\":\"true\"}\n\n"

            "Mixed AND + OR → each OR branch is its own object with its own AND conditions:\n"
            "  {\"age\":\"18-50\", \"gender\":\"female\", \"occupation\":\"farmer\", \"flag\":\"true\"},\n"
            "  {\"age\":\"18-50\", \"gender\":\"female\", \"occupation\":\"fisherman\", \"flag\":\"true\"}\n\n"

            "Exclusion/disqualifying condition → separate object with exclude:true:\n"
            "  {\"residence\":\"NRI\", \"exclude\":true, \"flag\":\"false\"}\n\n"

            "LAST ROW must always be: {\"flag\":\"false\"}\n\n"

            "ALLOWED RULE KEYS:\n"
            "age, gender, occupation, maritalStatus, socioEconomicCategory,\n"
            "residence, disability, minDurationDays, boardRegistration,\n"
            "rtoRegistration, drivingLicense, medicalCertificate, exclude, flag\n\n"

            "UNKNOWN/UNEXPECTED CONDITIONS — KEY NAMING RULES:\n"
            "If a condition does not match any allowed key, create a new snake_case key.\n"
            "Follow these rules to name it:\n"
            "  1. Use lowercase words joined by underscores: must_have_training\n"
            "  2. Keep it short — max 4 words.\n"
            "  3. If the condition is long, use initials of each main word joined by underscores.\n"
            "     Example: 'Must have completed government safety training program' → govt_safety_training\n"
            "     Example: 'Annual household income below 1 lakh' → annual_household_income\n"
            "     Example: 'Must be a permanent resident of Chhattisgarh for 5 years' → min_residence_years\n"
            "  4. The key name must clearly hint at what the condition is.\n"
            "  5. The value must be the exact condition as written in the text.\n"
            "  GOOD: {\"govt_safety_training\": \"Must have completed government safety training program\", \"flag\":\"true\"}\n"
            "  BAD:  {\"other\": \"Must have completed government safety training program\", \"flag\":\"true\"}\n\n"

            "STRICT RULES:\n"
            "- Extract only what is explicitly written. Never assume or invent.\n"
            "- If a field is not mentioned in the text, omit it entirely from that rule object.\n"
            "- If schemeName/benefit/department is not in the text, set it to null.\n"
            "- Output raw JSON only. No markdown, no explanation, no extra text.\n\n"

            "EXAMPLES:\n\n"

            "--- EXAMPLE 1: AND logic ---\n"
            "TEXT: Widows aged 40-79 years belonging to BPL households are eligible "
            "under the Indira Gandhi National Widow Pension Scheme.\n"
            "OUTPUT:\n"
            "{\n"
            "  \"schemeName\": \"Indira Gandhi National Widow Pension Scheme\",\n"
            "  \"benefit\": null,\n"
            "  \"department\": null,\n"
            "  \"mtmTag\": \"Widow\",\n"
            "  \"documentsRequired\": [],\n"
            "  \"description\": \"Pension scheme for BPL widows aged 40 to 79 years\",\n"
            "  \"rules\": [\n"
            "    {\"age\": \"40-79\", \"maritalStatus\": \"widow\", \"socioEconomicCategory\": \"BPL\", \"flag\": \"true\"},\n"
            "    {\"flag\": \"false\"}\n"
            "  ]\n"
            "}\n\n"

            "--- EXAMPLE 2: OR logic ---\n"
            "TEXT: Farmers or fishermen aged 18-60 are eligible under the Kisan Sahay Yojna.\n"
            "OUTPUT:\n"
            "{\n"
            "  \"schemeName\": \"Kisan Sahay Yojna\",\n"
            "  \"benefit\": null,\n"
            "  \"department\": null,\n"
            "  \"mtmTag\": \"Farmer\",\n"
            "  \"documentsRequired\": [],\n"
            "  \"description\": \"Assistance scheme for farmers and fishermen aged 18 to 60\",\n"
            "  \"rules\": [\n"
            "    {\"age\": \"18-60\", \"occupation\": \"farmer\", \"flag\": \"true\"},\n"
            "    {\"age\": \"18-60\", \"occupation\": \"fisherman\", \"flag\": \"true\"},\n"
            "    {\"flag\": \"false\"}\n"
            "  ]\n"
            "}\n\n"

            "--- EXAMPLE 3: AND + OR + Exclusion ---\n"
            "TEXT: Female farmers or female weavers aged 18-55 from BPL households are eligible. "
            "NRI applicants are not eligible.\n"
            "OUTPUT:\n"
            "{\n"
            "  \"schemeName\": null,\n"
            "  \"benefit\": null,\n"
            "  \"department\": null,\n"
            "  \"mtmTag\": \"Farmer\",\n"
            "  \"documentsRequired\": [],\n"
            "  \"description\": \"Scheme for BPL female farmers and weavers aged 18 to 55\",\n"
            "  \"rules\": [\n"
            "    {\"age\": \"18-55\", \"gender\": \"female\", \"occupation\": \"farmer\", \"socioEconomicCategory\": \"BPL\", \"flag\": \"true\"},\n"
            "    {\"age\": \"18-55\", \"gender\": \"female\", \"occupation\": \"weaver\", \"socioEconomicCategory\": \"BPL\", \"flag\": \"true\"},\n"
            "    {\"residence\": \"NRI\", \"exclude\": true, \"flag\": \"false\"},\n"
            "    {\"flag\": \"false\"}\n"
            "  ]\n"
            "}\n\n"

            "--- EXAMPLE 4: Unknown condition → coined snake_case key ---\n"
            "TEXT: Applicants must be registered construction workers aged 18-60, "
            "must have completed a government safety training program, "
            "and annual household income must be below 1 lakh rupees.\n"
            "OUTPUT:\n"
            "{\n"
            "  \"schemeName\": null,\n"
            "  \"benefit\": null,\n"
            "  \"department\": null,\n"
            "  \"mtmTag\": \"Construction Worker\",\n"
            "  \"documentsRequired\": [],\n"
            "  \"description\": \"Scheme for low-income registered construction workers with safety training\",\n"
            "  \"rules\": [\n"
            "    {\n"
            "      \"age\": \"18-60\",\n"
            "      \"occupation\": \"construction worker\",\n"
            "      \"govt_safety_training\": \"Must have completed a government safety training program\",\n"
            "      \"annual_household_income\": \"Below 1 lakh rupees\",\n"
            "      \"flag\": \"true\"\n"
            "    },\n"
            "    {\"flag\": \"false\"}\n"
            "  ]\n"
            "}\n\n"

            "--- EXAMPLE 5: Long condition → initials-based key ---\n"
            "TEXT: Applicants must be permanent residents of Chhattisgarh for at least 5 years "
            "and must hold a valid ration card issued by the state government.\n"
            "OUTPUT:\n"
            "{\n"
            "  \"schemeName\": null,\n"
            "  \"benefit\": null,\n"
            "  \"department\": null,\n"
            "  \"mtmTag\": null,\n"
            "  \"documentsRequired\": [],\n"
            "  \"description\": \"Scheme for permanent Chhattisgarh residents with valid state ration card\",\n"
            "  \"rules\": [\n"
            "    {\n"
            "      \"residence\": \"Chhattisgarh\",\n"
            "      \"min_residence_years\": \"At least 5 years\",\n"
            "      \"state_ration_card\": \"Must hold a valid ration card issued by the state government\",\n"
            "      \"flag\": \"true\"\n"
            "    },\n"
            "    {\"flag\": \"false\"}\n"
            "  ]\n"
            "}\n\n"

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
