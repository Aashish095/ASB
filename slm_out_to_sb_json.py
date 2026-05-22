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
            "key":     key,
            "normalized_display": normalize_text(display_name),
            "tokens":  tokenize_text(display_name),
            "id":      make_uuid()
        })

    return mappings


# =========================================================
# FIXED OUTPUT COLUMNS  (right side of decision table)
# matches your real GoRules JSON exactly
# =========================================================

FIXED_OUTPUT_FIELDS = [
    ("flag",                  "Eligibility flag"),
    ("schemeName",            "Scheme Name"),
    ("benefit",               "Benefit"),
    ("eligibilityCriteria",   "Eligibility Criteria"),
    ("documentsRequired",     "Documents Required"),
    ("nationalState",         "National/State"),
    ("department",            "Department"),
    ("mtmTag",                "MTM Tag"),
    ("gender",                "Gender"),
    ("socioEconomicCategory", "Socio-economic Category"),
    ("occupation",            "Occupation"),
    ("ageMin",                "Age (Min)"),
    ("ageMax",                "Age (Max)"),
    ("description",           "Description"),
]


# =========================================================
# RULE FORMATTER  (input cell values)
# =========================================================

def normalize_condition(value):

    if value is None:
        return ""

    if isinstance(value, bool):
        return "true" if value else "false"

    value = str(value).strip()

    if value.lower() == "true":
        return "true"
    if value.lower() == "false":
        return "false"

    # range  18-50  →  [18..50], -999
    range_match = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", value)
    if range_match:
        return f"[{range_match.group(1)}..{range_match.group(2)}], -999"

    # comparison  >=18  <=200000
    if re.match(r"^(<=|>=|<|>)\s*\d+$", value):
        return f"{value}, -999"

    # multi-value  "Class 1,Class 2"
    if "," in value:
        items = [x.strip() for x in value.split(",") if x.strip()]
        parts = [f'contains($, "{item}")' for item in items]
        parts.append('""')
        return ", ".join(parts)

    # education keywords
    education_keywords = [
        "class", "graduate", "post graduation", "research",
        "mbbs", "engineering", "mba", "iti", "llb", "technical"
    ]
    if any(kw in value.lower() for kw in education_keywords):
        return f'contains($, "{value}"), ""'

    # default string
    return f'"{value}", ""'


# =========================================================
# OUTPUT CELL VALUE FORMATTER  (right side)
# =========================================================

def format_output_value(field_key: str, output_ctx: dict) -> str:
    """
    Build the expression string for each fixed output column.
    """

    flag_val = output_ctx.get("_row_flag", "true")

    if field_key == "flag":
        return str(flag_val).lower()

    # for exclusion / fallback rows — all outputs blank except flag
    if flag_val in ("false", False):
        return ""

    if field_key == "ageMin":
        age = output_ctx.get("_age_range")
        return str(age[0]) if age else ""

    if field_key == "ageMax":
        age = output_ctx.get("_age_range")
        return str(age[1]) if age else ""

    if field_key == "eligibilityCriteria":
        criteria = output_ctx.get("_eligibilityCriteria", [])
        return json.dumps(criteria) if criteria else ""

    if field_key == "documentsRequired":
        docs = output_ctx.get("documentsRequired") or []
        return json.dumps(docs)

    val = output_ctx.get(field_key)

    if val is None or val == "":
        return ""

    if isinstance(val, list):
        return json.dumps(val)

    return json.dumps(str(val))
# =========================================================
# INITIAL FUNCTION
# =========================================================

def generate_initial_function(fields):

    checks = []

    for field in fields:
        fkey  = field["key"]
        fname = field["display"]

        # age gets -999 fallback so range expressions still fire correctly
        if fkey == "age":
            checks.append(f"""
  if (
    input["{fkey}"] !== null &&
    input["{fkey}"] !== undefined &&
    input["{fkey}"] !== ""
  ) {{
    count++;
  }} else {{
    missing.push("{fname}");
    input["{fkey}"] = -999;
  }}
""")
        else:
            checks.append(f"""
  if (
    input["{fkey}"] != null &&
    input["{fkey}"] !== undefined &&
    input["{fkey}"] !== ""
  ) {{
    count++;
  }} else {{
    missing.push("{fname}");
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
  input["missing"]   = missing;

  return input;
}};
"""


# =========================================================
# OUTPUT FUNCTION  (unchanged — works with fixed outputs)
# =========================================================

OUTPUT_FUNCTION = """
/**
 * @param input
 * @param {{
 *  dayjs: import('dayjs')
 *  Big: import('big.js').BigConstructor
 * }} helpers
 */

const handler = (input, { dayjs, Big }) => {

  let scheme = input.$nodes["decisionTable"];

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

  if (scheme.flag === true) {
    if (scheme.schemeName)            data["schemeName"]            = scheme.schemeName;
    if (scheme.benefit)               data["benefit"]               = scheme.benefit;
    if (scheme.eligibilityCriteria)   data["eligibilityCriteria"]   = scheme.eligibilityCriteria;
    if (scheme.documentsRequired)     data["documentsRequired"]     = scheme.documentsRequired;
    if (scheme.nationalState)         data["nationalState"]         = scheme.nationalState;
    if (scheme.department)            data["department"]            = scheme.department;
    if (scheme.mtmTag)                data["mtmTag"]                = scheme.mtmTag;
    if (scheme.gender)                data["gender"]                = scheme.gender;
    if (scheme.socioEconomicCategory) data["socioEconomicCategory"] = scheme.socioEconomicCategory;
    if (scheme.occupation)            data["occupation"]            = scheme.occupation;
    if (scheme.ageMin)                data["ageMin"]                = scheme.ageMin;
    if (scheme.ageMax)                data["ageMax"]                = scheme.ageMax;
    if (scheme.description)           data["description"]           = scheme.description;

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


# =========================================================
# MARITAL STATUS
# =========================================================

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

STOP_WORDS = {
    "must", "have", "has", "be", "a", "an", "the", "and",
    "or", "of", "to", "in", "for", "with", "is", "are",
    "that", "by", "at", "on", "from", "this", "their",
    "which", "not", "should", "shall", "will", "been"
}


# =========================================================
# COIN SNAKE KEY  for unknown conditions
# =========================================================

def coin_snake_key(raw_key: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_]+", "_", raw_key.lower()).strip("_")
    parts   = [p for p in cleaned.split("_") if p]

    if len(parts) <= 4:
        return "_".join(parts)

    meaningful = [p for p in parts if p not in STOP_WORDS]

    if len(meaningful) <= 4:
        return "_".join(meaningful)

    return "_".join(w[0] for w in meaningful if w)


# =========================================================
# PARSE AGE RANGE from rule dict
# =========================================================

def parse_age_range(value: str):
    """Return (min, max) tuple if value is a range, else None."""
    m = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", str(value))
    if m:
        return (int(m.group(1)), int(m.group(2)))
    return None


# =========================================================
# BUILD ONE DECISION-TABLE ROW
# =========================================================

def build_single_rule_row(
    raw_rule_dict:  dict,
    field_mappings: list,
    output_ids:     dict,       # {field_key: uuid}
    extracted_json: dict,
    is_exclusion:   bool,
    flag_value:     str,
) -> dict:
    """
    LEFT  side  → input field UUIDs  (only what user provides)
    RIGHT side  → fixed output UUIDs (all metadata)
    """

    row            = {"_id": make_uuid()}
    matched_fields = set()
    row_unmatched  = []
    age_range      = None

    # ── LEFT SIDE: input conditions ───────────────────────────────────
    if not is_exclusion:
        for raw_key, raw_value in raw_rule_dict.items():

            if raw_key in SYSTEM_KEYS:
                continue

            normalized_key = normalize_text(raw_key)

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

                # track age range for ageMin / ageMax outputs
                if matched_field["key"] == "age":
                    age_range = parse_age_range(raw_value)

            else:
                coined = coin_snake_key(raw_key)
                row_unmatched.append(f"{coined}: {raw_value}")

    # fill unmatched input fields with blank
    for field in field_mappings:
        if field["id"] not in matched_fields:
            row[field["id"]] = ""

    # ── RIGHT SIDE: fixed output columns ─────────────────────────────

    # build a temporary context so format_output_value can read from it
    output_ctx = {
        **extracted_json,
        "_row_flag":           flag_value,
        "_age_range":          age_range,
        "_eligibilityCriteria": row_unmatched if row_unmatched else [],
    }

    for field_key, _label in FIXED_OUTPUT_FIELDS:
        row[output_ids[field_key]] = format_output_value(field_key, output_ctx)

    return row


# =========================================================
# BUILD ALL ROWS
# =========================================================

def build_rule_rows(extracted_json, field_mappings, output_ids):
    """
    true rows   → eligible (AND within row, OR across rows)
    exclude row → disqualifier (inputs blank, flag false)
    sentinel    → skipped (we add our own fallback)
    """

    rule_items  = extracted_json.get("rules", [])
    result_rows = []

    for raw_rule in rule_items:

        if not isinstance(raw_rule, dict):
            continue

        flag_val   = str(raw_rule.get("flag", "true")).lower()
        is_exclude = raw_rule.get("exclude", False) in (True, "true", "True")

        # skip sentinel {"flag":"false"} with no exclude
        if flag_val == "false" and not is_exclude:
            continue

        is_exclusion   = is_exclude and flag_val == "false"
        effective_flag = "false" if is_exclusion else "true"

        row = build_single_rule_row(
            raw_rule_dict  = raw_rule,
            field_mappings = field_mappings,
            output_ids     = output_ids,
            extracted_json = extracted_json,
            is_exclusion   = is_exclusion,
            flag_value     = effective_flag,
        )

        result_rows.append(row)

    # ── final fallback row (all inputs blank, flag false) ─────────────
    fallback = {"_id": make_uuid()}

    for field in field_mappings:
        fallback[field["id"]] = ""

    fallback_ctx = {**extracted_json, "_row_flag": "false", "_age_range": None, "_eligibilityCriteria": []}

    for field_key, _label in FIXED_OUTPUT_FIELDS:
        fallback[output_ids[field_key]] = format_output_value(field_key, fallback_ctx)

    result_rows.append(fallback)

    return result_rows


# =========================================================
# MAIN TRANSFORM
# =========================================================

def transform_to_gorules(extracted_json):

    input_node_id      = make_uuid()
    output_node_id     = make_uuid()
    initial_node_id    = make_uuid()
    decision_node_id   = make_uuid()
    output_function_id = make_uuid()

    # ── input fields (LEFT side) ──────────────────────────────────────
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

    # ── output columns (RIGHT side) ───────────────────────────────────
    output_ids  = {}   # field_key → uuid
    output_cols = []

    for field_key, field_label in FIXED_OUTPUT_FIELDS:
        fid = make_uuid()
        output_ids[field_key] = fid
        output_cols.append({
            "id":    fid,
            "type":  "expression",
            "field": field_key,
            "name":  field_label
        })

    # ── rules ─────────────────────────────────────────────────────────
    rules = build_rule_rows(
        extracted_json = extracted_json,
        field_mappings = field_mappings,
        output_ids     = output_ids,
    )

    # ── assemble graph ────────────────────────────────────────────────
    return {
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
                "position": {"x": 675,  "y": 95},
                "name":     "decisionTable",
                "content": {
                    "hitPolicy": "first",
                    "inputs":    input_fields,
                    "outputs":   output_cols,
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


# =========================================================
# TEST
# =========================================================

if __name__ == "__main__":

    extracted = {
        "schemeName":  "E-Rikshaw Sahayta Yojna",
        "benefit":     "Financial assistance for registered cycle rickshaw/auto drivers",
        "department":  "Labour",
        "mtmTag":      "Unorganized Labour",
        "nationalState": "State",

        # LEFT side — only fields the user actually provides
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

        "rules": [
            # OR branch 1
            {
                "age":                "18-50",
                "occupation":         "Cycle Rickshaw Driver",
                "boardRegistration":  "C.G. Unorganized Worker State Social Security Board",
                "rtoRegistration":    "true",
                "drivingLicense":     "CDL",
                "medicalCertificate": "true",
                "minDurationDays":    "90",
                "flag":               "true"
            },
            # OR branch 2
            {
                "age":                "18-50",
                "occupation":         "Auto Driver",
                "boardRegistration":  "C.G. Unorganized Worker State Social Security Board",
                "rtoRegistration":    "true",
                "drivingLicense":     "CDL",
                "medicalCertificate": "true",
                "minDurationDays":    "90",
                "flag":               "true"
            },
            # Exclusion
            {
                "residence": "NRI",
                "exclude":   True,
                "flag":      "false"
            },
            # Sentinel — auto-skipped
            {"flag": "false"}
        ]
    }

    result = transform_to_gorules(extracted)
    print(json.dumps(result, indent=2))