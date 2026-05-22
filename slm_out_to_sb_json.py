import uuid
import json
import re


# =========================================================
# UUID
# =========================================================

def make_uuid():
    return str(uuid.uuid4())


def make_field_key(field_name):
    value = re.sub(r"[^0-9a-zA-Z]+", " ", str(field_name)).strip()
    if not value:
        return f"field_{make_uuid().replace('-', '')[:8]}"

    parts = value.split()
    key = parts[0].lower() + "".join(part.capitalize() for part in parts[1:])

    if key and key[0].isdigit():
        key = f"field{key.capitalize()}"

    return key


def normalize_text(value):
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())


def tokenize_text(value):
    return [
        token
        for token in re.split(r"[^a-z0-9]+", str(value).lower())
        if token
    ]


def build_field_mappings(fields):
    mappings = []
    seen_keys = set()

    for field in fields:
        display_name = str(field).strip()
        key = make_field_key(display_name)

        if key in seen_keys:
            key = f"{key}{len(seen_keys) + 1}"

        seen_keys.add(key)

        mappings.append({
            "display": display_name,
            "key": key,
            "normalized_display": normalize_text(display_name),
            "tokens": tokenize_text(display_name),
            "id": make_uuid()
        })

    return mappings


# =========================================================
# RULE FORMATTER
# =========================================================

def normalize_condition(value):

    if value is None:
        return ""

    # ----------------------------------------
    # BOOLEAN
    # ----------------------------------------

    if isinstance(value, bool):
        return "true" if value else "false"

    value = str(value).strip()

    if value.lower() == "true":
        return "true"

    if value.lower() == "false":
        return "false"

    # ----------------------------------------
    # RANGE  40-79  -> [40..79], -999
    # ----------------------------------------

    range_match = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", value)
    if range_match:
        start = range_match.group(1)
        end   = range_match.group(2)
        return f"[{start}..{end}], -999"

    # ----------------------------------------
    # COMPARISON  <=250000  >=18
    # ----------------------------------------

    if re.match(r"^(<=|>=|<|>)\s*\d+$", value):
        return f"{value}, -999"

    # ----------------------------------------
    # MULTI VALUE  Class 1,Class 2
    # ----------------------------------------

    if "," in value:
        items = [x.strip() for x in value.split(",") if x.strip()]
        formatted = [f'contains($, "{item}")' for item in items]
        formatted.append('""')
        return ", ".join(formatted)

    # ----------------------------------------
    # EDUCATION
    # ----------------------------------------

    education_keywords = [
        "class", "graduate", "post graduation", "research",
        "mbbs", "engineering", "mba", "iti", "llb", "technical"
    ]
    if any(keyword in value.lower() for keyword in education_keywords):
        return f'contains($, "{value}"), ""'

    # ----------------------------------------
    # DEFAULT STRING
    # ----------------------------------------

    return f'"{value}", ""'


# =========================================================
# INITIAL FUNCTION
# =========================================================

def generate_initial_function(fields):

    checks = []

    for field in fields:
        field_key  = field["key"]
        field_name = field["display"]

        checks.append(f"""
  if (
    input["{field_key}"] != null &&
    input["{field_key}"] !== undefined &&
    input["{field_key}"] !== ""
  ) {{
    count++;
  }} else {{
    missing.push("{field_name}");
  }}
""")

    return f"""
/**
 * Dynamic Initial Function
 */

const handler = (input) => {{

  let count = 0;
  const missing = [];

  input["denominator"] = {len(fields)};

  {"".join(checks)}

  input["numerator"] = count;
  input["missing"] = missing;

  return input;
}};
"""


# =========================================================
# OUTPUT FUNCTION
# =========================================================

OUTPUT_FUNCTION = """
/**
 * @param input
 * @param {{
 *  dayjs: import('dayjs')
 *  Big: import('big.js').BigConstructor
 * }} helpers
 */

const handler = (input) => {

  let scheme = input.$nodes["decisionTable"];

  // =====================================
  // fallback
  // =====================================

  if (
    !scheme ||
    typeof scheme !== "object"
  ) {
    return { flag: false };
  }

  const data = {};

  if (scheme.output) {
    data["output"] = scheme.output;
  }

  data["flag"] = scheme.flag ?? false;

  // =====================================
  // proximity score
  // =====================================

  if (
    typeof input.numerator !== "undefined" &&
    typeof input.denominator !== "undefined" &&
    data["flag"] === true
  ) {
    data["proximityScore"] =
      `${input.numerator}/${input.denominator}`;

    data["proximityScoreFloat"] =
      Number(
        (input.numerator / input.denominator)
          .toString()
          .match(/^-?\\d+(?:\\.\\d{0,2})?/)[0]
      ).toFixed(2);

    data["proximityScoreFloat"] =
      Number(data["proximityScoreFloat"]);
  }

  // =====================================
  // eligible outputs
  // =====================================

  if (scheme.flag === true) {

    if (scheme.schemeName)
      data["schemeName"] = scheme.schemeName;

    if (scheme.description)
      data["description"] = scheme.description;

    if (scheme.documentsRequired)
      data["documentsRequired"] = scheme.documentsRequired;

    if (scheme.eligibilityCriteria)
      data["eligibilityCriteria"] = scheme.eligibilityCriteria;

    if (scheme.benefit)
      data["benefit"] = scheme.benefit;

    if (scheme.nationalState)
      data["nationalState"] = scheme.nationalState;

    if (scheme.department)
      data["department"] = scheme.department;

    if (scheme.mtmTag)
      data["mtmTag"] = scheme.mtmTag;

    if (scheme.gender)
      data["gender"] = scheme.gender;

    if (scheme.socioEconomicCategory)
      data["socioEconomicCategory"] = scheme.socioEconomicCategory;

    if (scheme.occupation)
      data["occupation"] = scheme.occupation;

    if (scheme.ageMin)
      data["ageMin"] = scheme.ageMin;

    if (scheme.ageMax)
      data["ageMax"] = scheme.ageMax;

    if (
      input.missing &&
      input.missing.length > 0
    ) {
      data["missingFields"] = input.missing;
    }
  }

  return data;
};
"""


MARITAL_STATUS_KEYWORDS = {
    "widow":     "Widowed",
    "widowed":   "Widowed",
    "widower":   "Widower",
    "married":   "Married",
    "unmarried": "Unmarried",
    "single":    "Single",
    "divorced":  "Divorced",
    "separated": "Separated"
}

SYSTEM_KEYS = {"flag", "exclude"}


# =========================================================
# FIELD INFERENCE  (unchanged from your original)
# =========================================================

def infer_field_from_rule(rule_text, field_mappings):
    rule_tokens = set(tokenize_text(rule_text))

    for field in field_mappings:
        field_tokens = field.get("tokens", [])
        if field_tokens and all(token in rule_tokens for token in field_tokens):
            return field

    for field in field_mappings:
        display = field["display"].lower()
        key     = field["key"].lower()

        if "marital" in display or "marital" in key:
            if any(kw in rule_tokens for kw in MARITAL_STATUS_KEYWORDS):
                return field

        if "gender" in display or "gender" in key:
            if any(kw in rule_tokens for kw in ["male", "female", "transgender"]):
                return field

        if "residence" in display or "residence" in key:
            if any(kw in rule_tokens for kw in
                   ["resident", "residence", "domicile", "rural", "urban", "village", "state"]):
                return field

        if "pension" in display or "pension" in key:
            if "pension" in rule_tokens:
                return field

        if display == "age" or key == "age":
            if "age" in rule_tokens or "years" in rule_tokens or "year" in rule_tokens:
                return field

    return None


def extract_condition_value(rule_text, field):
    value = str(rule_text).strip()
    display_pattern = re.escape(field["display"])
    key_pattern     = re.escape(field["key"])

    value = re.sub(
        rf"^\s*(?:{display_pattern}|{key_pattern})\s*[:\-]?\s*",
        "", value, flags=re.IGNORECASE
    ).strip()

    value = re.sub(
        r"^\s*(is|are|must be|should be|between)\s+",
        "", value, flags=re.IGNORECASE
    ).strip()

    lowered = value.lower()
    if lowered.startswith("between "):
        value = value[8:].strip()

    for keyword, normalized_value in MARITAL_STATUS_KEYWORDS.items():
        if keyword in lowered:
            return normalized_value

    if field["display"].lower() == "age" or field["key"].lower() == "age":
        range_match = re.search(r"(\d+)\s*(?:to|-)\s*(\d+)", value)
        if range_match:
            return f"{range_match.group(1)}-{range_match.group(2)}"

        comparison_match = re.search(r"(<=|>=|<|>)\s*(\d+)", value)
        if comparison_match:
            return f"{comparison_match.group(1)}{comparison_match.group(2)}"

    return value


# =========================================================
# RESOLVE UNKNOWN KEY → snake_case field key
# =========================================================

STOP_WORDS = {
    "must", "have", "has", "be", "a", "an", "the", "and",
    "or", "of", "to", "in", "for", "with", "is", "are",
    "that", "by", "at", "on", "from", "this", "their",
    "which", "not", "should", "shall", "will", "been"
}

def coin_snake_key(raw_key: str) -> str:
    """
    Convert an unknown/coined key from the LLM into a clean snake_case key.
    If the key is already short (<=4 words), clean and return it.
    If long, drop stop words and abbreviate remaining words to initials.
    """
    # already snake_case from LLM — just clean it up
    cleaned = re.sub(r"[^a-z0-9_]+", "_", raw_key.lower()).strip("_")
    parts   = [p for p in cleaned.split("_") if p]

    if len(parts) <= 4:
        return "_".join(parts)

    # too long — drop stop words, keep meaningful words
    meaningful = [p for p in parts if p not in STOP_WORDS]

    if len(meaningful) <= 4:
        return "_".join(meaningful)

    # still long — use initials of meaningful words
    return "_".join(w[0] for w in meaningful if w)


# =========================================================
# BUILD A SINGLE RULE ROW
# =========================================================

def build_single_rule_row(
    raw_rule_dict: dict,
    field_mappings: list,
    output_mapping: dict,
    extracted_json: dict,
    is_exclusion: bool,
    flag_value: str,
    unmatched_accumulator: list
) -> dict:
    """
    Convert one rule dict from the LLM JSON into one GoRules decision-table row.

    - Known fields  → matched via field_mappings
    - Unknown keys  → coined snake_case key added to eligibilityCriteria
    - is_exclusion  → all input cells blank, flag = false
    """

    row = {"_id": make_uuid()}
    matched_fields = set()
    row_unmatched  = []

    if not is_exclusion:
        for raw_key, raw_value in raw_rule_dict.items():

            if raw_key in SYSTEM_KEYS:
                continue

            normalized_key = normalize_text(raw_key)

            # ── try to match against known field_mappings ──────────────
            matched_field = next(
                (
                    f for f in field_mappings
                    if normalized_key in {
                        f["normalized_display"],
                        normalize_text(f["key"])
                    }
                ),
                None
            )

            if matched_field:
                row[matched_field["id"]] = normalize_condition(raw_value)
                matched_fields.add(matched_field["id"])

            else:
                # ── unknown / coined key ───────────────────────────────
                coined = coin_snake_key(raw_key)
                row_unmatched.append(f"{coined}: {raw_value}")

        unmatched_accumulator.extend(row_unmatched)

    # fill any unmatched input fields with blank
    for field in field_mappings:
        if field["id"] not in matched_fields:
            row[field["id"]] = ""

    # ── outputs ────────────────────────────────────────────────────────
    row[output_mapping["flag"]]                 = flag_value
    row[output_mapping["schemeName"]]           = json.dumps(extracted_json.get("schemeName") or "")
    row[output_mapping["documentsRequired"]]    = json.dumps(extracted_json.get("documentsRequired") or [])
    row[output_mapping["description"]]          = json.dumps(extracted_json.get("description") or "")

    # eligibilityCriteria: per-row unmatched conditions
    row[output_mapping["eligibilityCriteria"]]  = json.dumps(row_unmatched) if row_unmatched else "[]"

    return row


# =========================================================
# BUILD ALL RULE ROWS  (OR / AND / exclusion aware)
# =========================================================

def build_rule_rows(extracted_json, field_mappings, output_mapping):
    """
    Each dict in extracted_json["rules"] becomes ONE decision-table row:

      flag = "true"            → normal eligible row  (AND within the row)
      flag = "false" + exclude → exclusion row  (input cells blank, flag false)
      flag = "false" (last)   → fallback row  (all blank, flag false) — added automatically

    Multiple "true" rows = OR logic (GoRules hits first match).
    """

    rule_items      = extracted_json.get("rules", [])
    all_unmatched   = []   # collected across all rows (for debugging if needed)
    result_rows     = []

    for raw_rule in rule_items:

        if not isinstance(raw_rule, dict):
            continue

        flag_val    = str(raw_rule.get("flag", "true")).lower()
        is_exclude  = raw_rule.get("exclude", False) in (True, "true", "True")

        # ── skip the sentinel {"flag":"false"} — we add our own fallback ──
        if flag_val == "false" and not is_exclude:
            continue

        is_exclusion = flag_val == "false" and is_exclude
        effective_flag = "false" if is_exclusion else "true"

        row = build_single_rule_row(
            raw_rule_dict        = raw_rule,
            field_mappings       = field_mappings,
            output_mapping       = output_mapping,
            extracted_json       = extracted_json,
            is_exclusion         = is_exclusion,
            flag_value           = effective_flag,
            unmatched_accumulator= all_unmatched
        )

        result_rows.append(row)

    # ── always append the final fallback row ──────────────────────────
    fallback = {"_id": make_uuid()}

    for field in field_mappings:
        fallback[field["id"]] = ""

    fallback[output_mapping["flag"]]              = "false"
    fallback[output_mapping["schemeName"]]        = '""'
    fallback[output_mapping["documentsRequired"]] = "[]"
    fallback[output_mapping["description"]]       = '""'
    fallback[output_mapping["eligibilityCriteria"]]= "[]"

    result_rows.append(fallback)

    return result_rows


# =========================================================
# MAIN TRANSFORM  (unchanged structure)
# =========================================================

def transform_to_gorules(extracted_json):

    input_node_id       = make_uuid()
    output_node_id      = make_uuid()
    initial_node_id     = make_uuid()
    decision_node_id    = make_uuid()
    output_function_id  = make_uuid()

    field_mappings = build_field_mappings(extracted_json["fields"])

    input_fields = [
        {
            "id":    field["id"],
            "type":  "expression",
            "field": field["key"],
            "name":  field["display"]
        }
        for field in field_mappings
    ]

    outputs        = []
    output_mapping = {}

    for field_name in ["flag", "schemeName", "documentsRequired", "description", "eligibilityCriteria"]:
        field_id = make_uuid()
        output_mapping[field_name] = field_id
        outputs.append({
            "id":    field_id,
            "type":  "expression",
            "field": field_name,
            "name":  field_name
        })

    rules = build_rule_rows(
        extracted_json = extracted_json,
        field_mappings = field_mappings,
        output_mapping = output_mapping
    )

    gorules_json = {

        "contentType": "application/vnd.gorules.decision",

        "nodes": [

            {
                "id":       input_node_id,
                "type":     "inputNode",
                "position": {"x": 75,   "y": 150},
                "name":     "request"
            },

            {
                "id":       output_node_id,
                "type":     "outputNode",
                "position": {"x": 1320, "y": 135},
                "name":     "response"
            },

            {
                "id":       initial_node_id,
                "type":     "functionNode",
                "position": {"x": 395,  "y": 215},
                "name":     "initial",
                "content":  generate_initial_function(field_mappings)
            },

            {
                "id":       decision_node_id,
                "type":     "decisionTableNode",
                "position": {"x": 675,  "y": 105},
                "name":     "decisionTable",
                "content": {
                    "hitPolicy": "first",
                    "inputs":    input_fields,
                    "outputs":   outputs,
                    "rules":     rules
                }
            },

            {
                "id":       output_function_id,
                "type":     "functionNode",
                "position": {"x": 975,  "y": 275},
                "name":     "output",
                "content":  OUTPUT_FUNCTION
            }
        ],

        "edges": [
            {
                "id":       make_uuid(),
                "sourceId": input_node_id,
                "type":     "edge",
                "targetId": initial_node_id
            },
            {
                "id":       make_uuid(),
                "sourceId": initial_node_id,
                "type":     "edge",
                "targetId": decision_node_id
            },
            {
                "id":       make_uuid(),
                "sourceId": decision_node_id,
                "type":     "edge",
                "targetId": output_function_id
            },
            {
                "id":       make_uuid(),
                "sourceId": output_function_id,
                "type":     "edge",
                "targetId": output_node_id
            },
            {
                "id":       make_uuid(),
                "sourceId": initial_node_id,
                "type":     "edge",
                "targetId": output_function_id
            }
        ]
    }

    return gorules_json


# =========================================================
# TEST  — covers OR / AND / exclusion / unknown keys
# =========================================================

if __name__ == "__main__":

    extracted = {

        "schemeName": "E-Rikshaw Sahayta Yojna",
        "benefit":    "Financial assistance for registered cycle rickshaw/auto drivers",
        "department": "Labour",
        "mtmTag":     "Unorganized Labour",

        "fields": [
            "age",
            "occupation",
            "boardRegistration",
            "rtoRegistration",
            "drivingLicense",
            "medicalCertificate",
            "minDurationDays"
        ],

        "documentsRequired": [
            "Aadhaar Card",
            "Bank Passbook",
            "RTO Registration",
            "Commercial Vehicle Driving License (CDL)",
            "Medical Certificate",
            "Registration Certificate"
        ],

        "description": "Financial assistance for registered cycle rickshaw/auto drivers",

        # OR logic  →  2 true rows
        # Exclusion →  1 false+exclude row
        # Fallback  →  added automatically

        "rules": [

            # OR branch 1 — cycle rickshaw driver
            {
                "age":               "18-50",
                "occupation":        "Cycle Rickshaw Driver",
                "boardRegistration": "C.G. Unorganized Worker State Social Security Board",
                "rtoRegistration":   "true",
                "drivingLicense":    "CDL",
                "medicalCertificate":"true",
                "minDurationDays":   "90",
                "flag":              "true"
            },

            # OR branch 2 — auto driver
            {
                "age":               "18-50",
                "occupation":        "Auto Driver",
                "boardRegistration": "C.G. Unorganized Worker State Social Security Board",
                "rtoRegistration":   "true",
                "drivingLicense":    "CDL",
                "medicalCertificate":"true",
                "minDurationDays":   "90",
                "flag":              "true"
            },

            # Exclusion row
            {
                "residence": "NRI",
                "exclude":   True,
                "flag":      "false"
            },

            # Sentinel — skipped automatically, fallback added instead
            {"flag": "false"}
        ]
    }

    result = transform_to_gorules(extracted)
    print(json.dumps(result, indent=2))