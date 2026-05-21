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
    # RANGE
    # 40-79
    # -> [40..79], -999
    # ----------------------------------------

    range_match = re.match(
        r"^\s*(\d+)\s*-\s*(\d+)\s*$",
        value
    )

    if range_match:

        start = range_match.group(1)
        end = range_match.group(2)

        return f"[{start}..{end}], -999"

    # ----------------------------------------
    # COMPARISON
    # <=250000
    # >=18
    # ----------------------------------------

    if re.match(
        r"^(<=|>=|<|>)\s*\d+$",
        value
    ):
        return f"{value}, -999"

    # ----------------------------------------
    # MULTI VALUE
    # Class 1,Class 2
    # 3 - 5,6 - 7
    # ----------------------------------------

    if "," in value:

        items = [
            x.strip()
            for x in value.split(",")
            if x.strip()
        ]

        formatted = []

        for item in items:

            formatted.append(
                f'contains($, "{item}")'
            )

        formatted.append('""')

        return ", ".join(formatted)

    # ----------------------------------------
    # EDUCATION
    # ----------------------------------------

    education_keywords = [
        "class",
        "graduate",
        "post graduation",
        "research",
        "mbbs",
        "engineering",
        "mba",
        "iti",
        "llb",
        "technical"
    ]

    if any(
        keyword in value.lower()
        for keyword in education_keywords
    ):

        return f'contains($, "{value}"), ""'

    # ----------------------------------------
    # DEFAULT STRING
    # Uttar Pradesh
    # Female
    # Yes
    # Widow
    # ----------------------------------------

    return f"\"{value}\", \"\""


# =========================================================
# INITIAL FUNCTION
# =========================================================

def generate_initial_function(fields):

    checks = []

    for field in fields:
        field_key = field["key"]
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

    return {
      flag: false
    };
  }

  const data = {};

  // optional generic output
  if (scheme.output) {
    data["output"] = scheme.output;
  }

  // eligibility flag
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
        (
          input.numerator /
          input.denominator
        )
        .toString()
        .match(
          /^-?\\d+(?:\\.\\d{0,2})?/
        )[0]
      ).toFixed(2);

    data["proximityScoreFloat"] =
      Number(data["proximityScoreFloat"]);
  }

  // =====================================
  // eligible outputs
  // =====================================

 if (scheme.flag === true) {

    // -----------------------------------------
    // CORE
    // -----------------------------------------

    if (scheme.schemeName)
      data["schemeName"] =
        scheme.schemeName;

    if (scheme.description)
      data["description"] =
        scheme.description;

    if (scheme.documentsRequired)
      data["documentsRequired"] =
        scheme.documentsRequired;

    if (scheme.eligibilityCriteria)
      data["eligibilityCriteria"] =
        scheme.eligibilityCriteria;

    // -----------------------------------------
    // OPTIONAL METADATA
    // -----------------------------------------

    if (scheme.benefit)
      data["benefit"] =
        scheme.benefit;

    if (scheme.eligibilityCriteria)
      data["eligibilityCriteria"] =
        scheme.eligibilityCriteria;

    if (scheme.nationalState)
      data["nationalState"] =
        scheme.nationalState;

    if (scheme.department)
      data["department"] =
        scheme.department;

    if (scheme.mtmTag)
      data["mtmTag"] =
        scheme.mtmTag;

    if (scheme.gender)
      data["gender"] =
        scheme.gender;

    if (scheme.socioEconomicCategory)
      data["socioEconomicCategory"] =
        scheme.socioEconomicCategory;

    if (scheme.occupation)
      data["occupation"] =
        scheme.occupation;

    if (scheme.ageMin)
      data["ageMin"] =
        scheme.ageMin;

    if (scheme.ageMax)
      data["ageMax"] =
        scheme.ageMax;

    // -----------------------------------------
    // MISSING FIELDS
    // -----------------------------------------

    if (
      input.missing &&
      input.missing.length > 0
    ) {

      data["missingFields"] =
        input.missing;
    }
  }

  return data;
};
"""


MARITAL_STATUS_KEYWORDS = {
    "widow": "Widowed",
    "widowed": "Widowed",
    "widower": "Widower",
    "married": "Married",
    "unmarried": "Unmarried",
    "single": "Single",
    "divorced": "Divorced",
    "separated": "Separated"
}


def infer_field_from_rule(rule_text, field_mappings):
    normalized_rule = normalize_text(rule_text)
    rule_tokens = set(tokenize_text(rule_text))

    for field in field_mappings:
        field_tokens = field.get("tokens", [])
        if field_tokens and all(token in rule_tokens for token in field_tokens):
            return field

    for field in field_mappings:
        display = field["display"].lower()
        key = field["key"].lower()

        if "marital" in display or "marital" in key:
            if any(keyword in rule_tokens for keyword in MARITAL_STATUS_KEYWORDS):
                return field

        if "gender" in display or "gender" in key:
            if any(keyword in rule_tokens for keyword in ["male", "female", "transgender"]):
                return field

        if "residence" in display or "residence" in key:
            if any(keyword in rule_tokens for keyword in ["resident", "residence", "domicile", "rural", "urban", "village", "state"]):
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
    key_pattern = re.escape(field["key"])

    value = re.sub(
        rf"^\s*(?:{display_pattern}|{key_pattern})\s*[:\-]?\s*",
        "",
        value,
        flags=re.IGNORECASE
    ).strip()

    value = re.sub(r"^\s*(is|are|must be|should be|between)\s+", "", value, flags=re.IGNORECASE).strip()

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


def build_rule_rows(extracted_json, field_mappings, output_mapping):
    rule_items = extracted_json.get("rules", [])
    matched_rule = {"_id": make_uuid()}
    unmatched_rules = []
    matched_fields = set()
    explicit_flag = None

    for raw_rule in rule_items:
        if isinstance(raw_rule, dict):
            for key, value in raw_rule.items():
                if key == "flag":
                    explicit_flag = value
                    continue

                normalized_key = normalize_text(key)
                matched_field = next(
                    (
                        field
                        for field in field_mappings
                        if normalized_key in {
                            field["normalized_display"],
                            normalize_text(field["key"])
                        }
                    ),
                    None
                )

                if matched_field is None:
                    unmatched_rules.append(f"{key}: {value}")
                    continue

                matched_rule[matched_field["id"]] = normalize_condition(value)
                matched_fields.add(matched_field["id"])
            continue

        if not isinstance(raw_rule, str):
            continue

        matched_field = infer_field_from_rule(raw_rule, field_mappings)

        if matched_field is None:
            unmatched_rules.append(raw_rule)
            continue

        raw_value = extract_condition_value(raw_rule, matched_field)
        matched_rule[matched_field["id"]] = normalize_condition(raw_value)
        matched_fields.add(matched_field["id"])

    for field in field_mappings:
        if field["id"] not in matched_fields:
            matched_rule.setdefault(field["id"], "")

    matched_rule[output_mapping["flag"]] = explicit_flag if explicit_flag is not None else "true"
    matched_rule[output_mapping["schemeName"]] = json.dumps(extracted_json.get("schemeName", ""))
    matched_rule[output_mapping["documentsRequired"]] = json.dumps(extracted_json.get("documentsRequired", []))
    matched_rule[output_mapping["description"]] = json.dumps(extracted_json.get("description", ""))
    matched_rule[output_mapping["eligibilityCriteria"]] = json.dumps(
        unmatched_rules if unmatched_rules else [str(item).strip() for item in rule_items if str(item).strip()]
    )

    fallback_rule = {"_id": make_uuid()}

    for field in field_mappings:
        fallback_rule[field["id"]] = ""

    fallback_rule[output_mapping["flag"]] = "false"
    fallback_rule[output_mapping["schemeName"]] = "\"\""
    fallback_rule[output_mapping["documentsRequired"]] = "[]"
    fallback_rule[output_mapping["description"]] = "\"\""
    fallback_rule[output_mapping["eligibilityCriteria"]] = "[]"

    return [matched_rule, fallback_rule]


# =========================================================
# MAIN TRANSFORM
# =========================================================

def transform_to_gorules(extracted_json):

    # =====================================================
    # NODE IDS
    # =====================================================

    input_node_id = make_uuid()
    output_node_id = make_uuid()
    initial_node_id = make_uuid()
    decision_node_id = make_uuid()
    output_function_id = make_uuid()

    # =====================================================
    # INPUTS
    # =====================================================

    field_mappings = build_field_mappings(extracted_json["fields"])

    input_fields = []

    for field in field_mappings:

        input_fields.append({
            "id": field["id"],
            "type": "expression",
            "field": field["key"],
            "name": field["display"]
        })

    # =====================================================
    # OUTPUTS
    # =====================================================

    outputs = []

    output_fields = [
        "flag",
        "schemeName",
        "documentsRequired",
        "description",
        "eligibilityCriteria"
    ]

    output_mapping = {}

    for field in output_fields:

        field_id = make_uuid()

        output_mapping[field] = field_id

        outputs.append({
            "id": field_id,
            "type": "expression",
            "field": field,
            "name": field
        })

    # =====================================================
    # RULES
    # =====================================================

    rules = build_rule_rows(
        extracted_json=extracted_json,
        field_mappings=field_mappings,
        output_mapping=output_mapping
    )

    # =====================================================
    # FINAL GRAPH
    # =====================================================

    gorules_json = {

        "contentType":
            "application/vnd.gorules.decision",

        "nodes": [

            # ------------------------------------------------
            # INPUT NODE
            # ------------------------------------------------

            {
                "id": input_node_id,
                "type": "inputNode",
                "position": {
                    "x": 75,
                    "y": 150
                },
                "name": "request"
            },

            # ------------------------------------------------
            # OUTPUT NODE
            # ------------------------------------------------

            {
                "id": output_node_id,
                "type": "outputNode",
                "position": {
                    "x": 1320,
                    "y": 135
                },
                "name": "response"
            },

            # ------------------------------------------------
            # INITIAL FUNCTION
            # ------------------------------------------------

            {
                "id": initial_node_id,
                "type": "functionNode",
                "position": {
                    "x": 395,
                    "y": 215
                },
                "name": "initial",
                "content":
                    generate_initial_function(
                        field_mappings
                    )
            },

            # ------------------------------------------------
            # DECISION TABLE
            # ------------------------------------------------

            {
                "id": decision_node_id,
                "type": "decisionTableNode",
                "position": {
                    "x": 675,
                    "y": 105
                },
                "name": "decisionTable",

                "content": {

                    "hitPolicy": "first",

                    "inputs": input_fields,

                    "outputs": outputs,

                    "rules": rules
                }
            },

            # ------------------------------------------------
            # OUTPUT FUNCTION
            # ------------------------------------------------

            {
                "id": output_function_id,
                "type": "functionNode",
                "position": {
                    "x": 975,
                    "y": 275
                },
                "name": "output",
                "content": OUTPUT_FUNCTION
            }
        ],

        # =================================================
        # EDGES
        # =================================================

        "edges": [

            # request -> initial

            {
                "id": make_uuid(),
                "sourceId": input_node_id,
                "type": "edge",
                "targetId": initial_node_id
            },

            # initial -> decision table

            {
                "id": make_uuid(),
                "sourceId": initial_node_id,
                "type": "edge",
                "targetId": decision_node_id
            },

            # decision table -> output function

            {
                "id": make_uuid(),
                "sourceId": decision_node_id,
                "type": "edge",
                "targetId": output_function_id
            },

            # output function -> response

            {
                "id": make_uuid(),
                "sourceId": output_function_id,
                "type": "edge",
                "targetId": output_node_id
            },

            # IMPORTANT
            # initial -> output function

            {
                "id": make_uuid(),
                "sourceId": initial_node_id,
                "type": "edge",
                "targetId": output_function_id
            }
        ]
    }

    return gorules_json


# =========================================================
# TEST
# =========================================================

if __name__ == "__main__":

    extracted = {

        "schemeName":
            "Mukhyamantri Samuhik Vivah Yojana",

        "fields": [
            "statePermanent",
            "annualFamilyIncome",
            "gender",
            "age"
        ],

        "rules": [

            {
                "statePermanent":
                    "Uttar Pradesh",

                "annualFamilyIncome":
                    "<=200000",

                "gender":
                    "Female",

                "age":
                    ">=18",

                "flag":
                    "true"
            },

            {
                "statePermanent":
                    "Uttar Pradesh",

                "annualFamilyIncome":
                    "<=200000",

                "gender":
                    "Male",

                "age":
                    ">=21",

                "flag":
                    "true"
            }
        ],

        "documentsRequired": [
            "Aadhar Card",
            "Income Certificate",
            "Bank Passbook"
        ],

        "description":
            "Marriage assistance scheme"
    }

    result = transform_to_gorules(extracted)

    print(
        json.dumps(
            result,
            indent=2
        )
    )
