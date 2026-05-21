from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, ValidationError

from slm_out_to_sb_json import transform_to_gorules


class ExtractedEligibility(BaseModel):
    schemeName: str = ""
    fields: list[str] = Field(default_factory=list)
    rules: list[Any] = Field(default_factory=list)
    documentsRequired: list[str] = Field(default_factory=list)
    description: str = ""


ExtractedEligibility.model_rebuild()


def transform_extracted_json(extracted_json: dict[str, Any]) -> dict[str, Any]:
    normalized = _normalize_extracted_json(extracted_json)
    return transform_to_gorules(normalized.model_dump())


def _normalize_extracted_json(extracted_json: dict[str, Any]) -> ExtractedEligibility:
    try:
        candidate = dict(extracted_json)
        candidate["fields"] = _coerce_string_list(candidate.get("fields"))
        candidate["documentsRequired"] = _coerce_string_list(candidate.get("documentsRequired"))
        candidate["rules"] = _coerce_rules(candidate.get("rules"))
        candidate["schemeName"] = _coerce_string(candidate.get("schemeName"))
        candidate["description"] = _coerce_string(candidate.get("description"))
        return ExtractedEligibility.model_validate(candidate)
    except ValidationError as exc:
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
