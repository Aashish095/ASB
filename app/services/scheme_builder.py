from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, ValidationError

from .slm_out_to_sb_json import transform_to_gorules
from app.core.logging import logger


class ExtractedEligibility(BaseModel):
    schemeName: str = ""
    benefit: str = ""
    department: str = ""
    mtmTag: str = ""
    nationalState: str = ""
    fields: list[str] = Field(default_factory=list)
    rules: list[Any] = Field(default_factory=list)
    documentsRequired: list[str] = Field(default_factory=list)
    description: str = ""


ExtractedEligibility.model_rebuild()


def transform_extracted_json(extracted_json: dict[str, Any]) -> dict[str, Any]:
    normalized = _normalize_extracted_json(extracted_json)

    # Log critical fields for debugging
    if not normalized.schemeName:
        logger.warning("Missing schemeName in extracted eligibility JSON")
    if not normalized.benefit:
        logger.warning("Missing benefit in extracted eligibility JSON")
    if not normalized.department:
        logger.warning("Missing department in extracted eligibility JSON")
    if not normalized.mtmTag:
        logger.warning("Missing mtmTag in extracted eligibility JSON")
    if not normalized.nationalState:
        logger.warning("Missing nationalState in extracted eligibility JSON")

    logger.debug(
        "Extracted eligibility: scheme=%s, benefit=%s, dept=%s, mtmTag=%s, state=%s, rules=%d",
        normalized.schemeName or "NULL",
        normalized.benefit or "NULL",
        normalized.department or "NULL",
        normalized.mtmTag or "NULL",
        normalized.nationalState or "NULL",
        len(normalized.rules)
    )

    return transform_to_gorules(normalized.model_dump())


def _normalize_extracted_json(extracted_json: dict[str, Any]) -> ExtractedEligibility:
    try:
        logger.debug("Raw extracted_json keys: %s", list(extracted_json.keys()))

        candidate = dict(extracted_json)
        candidate["fields"] = _coerce_string_list(candidate.get("fields"))
        candidate["documentsRequired"] = _coerce_string_list(candidate.get("documentsRequired"))
        candidate["rules"] = _coerce_rules(candidate.get("rules"))
        candidate["schemeName"] = _coerce_string(candidate.get("schemeName"))
        candidate["benefit"] = _coerce_string(candidate.get("benefit"))
        candidate["department"] = _coerce_string(candidate.get("department"))
        candidate["mtmTag"] = _coerce_string(candidate.get("mtmTag"))
        candidate["nationalState"] = _coerce_string(candidate.get("nationalState"))
        candidate["description"] = _coerce_string(candidate.get("description"))

        result = ExtractedEligibility.model_validate(candidate)
        logger.debug("Normalized extracted_json: schemeName=%s, benefit=%s, dept=%s",
                    result.schemeName, result.benefit, result.department)
        return result
    except ValidationError as exc:
        logger.error("Validation error in extracted eligibility JSON: %s", exc)
        raise ValueError(f"Invalid extracted eligibility JSON: {exc}") from exc


def _coerce_rules(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return [
            item
            for item in value
            if isinstance(item, (dict, str)) and str(item).strip()
        ]
    if isinstance(value, dict):
        return [value]
    if isinstance(value, str):
        stripped = value.strip()
        return [stripped] if stripped else []
    return []


def _coerce_string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        return [part.strip() for part in stripped.split(",") if part.strip()]
    return [str(value).strip()] if str(value).strip() else []


def _coerce_string(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()
