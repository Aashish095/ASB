import uuid
import json
import re


# =========================================================
# UUID
# =========================================================

def make_uuid():
    return str(uuid.uuid4())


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

        checks.append(f"""
  if (
    input.{field} != null &&
    input.{field} !== undefined &&
    input.{field} !== ""
  ) {{
    count++;
  }} else {{
    missing.push("{field}");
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

    input_fields = []
    input_field_ids = {}

    for field in extracted_json["fields"]:

        field_id = make_uuid()

        input_field_ids[field] = field_id

        input_fields.append({
            "id": field_id,
            "type": "expression",
            "field": field,
            "name": field
        })

    # =====================================================
    # OUTPUTS
    # =====================================================

    outputs = []

    output_fields = [
        "flag",
        "schemeName",
        "documentsRequired",
        "description"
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

    rules = []

    # -----------------------------------------------------
    # MAIN RULE
    # ALL CONDITIONS IN SINGLE ROW
    # -----------------------------------------------------

    main_rule = {
        "_id": make_uuid()
    }

    for raw_rule in extracted_json["rules"]:

        for key, value in raw_rule.items():

            # flag
            if key == "flag":

                main_rule[
                    output_mapping["flag"]
                ] = value

                continue

            # input fields
            if key in input_field_ids:

                main_rule[
                    input_field_ids[key]
                ] = normalize_condition(value)

    # -----------------------------------------------------
    # OUTPUT VALUES
    # -----------------------------------------------------

    main_rule[
        output_mapping["schemeName"]
    ] = f"\"{extracted_json['schemeName']}\""

    main_rule[
        output_mapping["documentsRequired"]
    ] = json.dumps(
        extracted_json.get(
            "documentsRequired",
            []
        )
    )

    main_rule[
        output_mapping["description"]
    ] = f"\"{extracted_json.get('description', '')}\""

    rules.append(main_rule)

    # -----------------------------------------------------
    # FALLBACK RULE
    # -----------------------------------------------------

    fallback_rule = {
        "_id": make_uuid()
    }

    # empty inputs
    for field_id in input_field_ids.values():

        fallback_rule[field_id] = ""

    # outputs
    fallback_rule[
        output_mapping["flag"]
    ] = "false"

    fallback_rule[
        output_mapping["schemeName"]
    ] = "\"\""

    fallback_rule[
        output_mapping["documentsRequired"]
    ] = "[]"

    fallback_rule[
        output_mapping["description"]
    ] = "\"\""

    rules.append(fallback_rule)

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
                        extracted_json["fields"]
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