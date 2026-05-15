import uuid
import json


INITIAL_FUNCTION = """
const handler = (input) => {
  let count = 0;
  const missing = [];

  input["denominator"] = Object.keys(input).length;

  for (const key of Object.keys(input)) {
    if (input[key] != null && input[key] !== "") {
      count++;
    } else {
      missing.push(key);
    }
  }

  input["numerator"] = count;
  input["missing"] = missing;

  return input;
};
"""


OUTPUT_FUNCTION = """
const handler = (input) => {
  let scheme = input.$nodes["decisionTable"];

  if (
    scheme &&
    typeof scheme === "object" &&
    Object.keys(scheme).length > 0
  ) {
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
    }

    if (scheme.flag === true) {
      if (scheme.description)
        data["description"] = scheme.description;

      if (scheme.documentsRequired)
        data["documentsRequired"] =
          scheme.documentsRequired;
    }

    return data;
  }

  return { flag: false };
};
"""


def make_uuid():
    return str(uuid.uuid4())


def normalize_condition(value):
    """
    Normalize extracted conditions into GoRules-compatible syntax
    """

    if isinstance(value, str):

        value = value.strip()

        # age range
        if "-" in value and value.replace("-", "").isdigit():
            parts = value.split("-")
            return f">={parts[0]} && <={parts[1]}"

        # gender normalization
        if value.lower() == "female":
            return "\"Female\""

        if value.lower() == "male":
            return "\"Male\""

        return value

    return str(value)


def transform_to_gorules(extracted_json):

    input_node_id = make_uuid()
    output_node_id = make_uuid()
    initial_node_id = make_uuid()
    decision_node_id = make_uuid()
    output_function_id = make_uuid()

    input_fields = []
    input_field_ids = {}

    # Build inputs
    for field in extracted_json["fields"]:

        field_id = make_uuid()

        input_field_ids[field] = field_id

        input_fields.append({
            "id": field_id,
            "type": "expression",
            "field": field,
            "name": field
        })

    # Build outputs
    outputs = []

    output_mapping = {
        "output": make_uuid(),
        "flag": make_uuid(),
        "documentsRequired": make_uuid(),
        "description": make_uuid()
    }

    for field, field_id in output_mapping.items():

        outputs.append({
            "id": field_id,
            "type": "expression",
            "field": field,
            "name": field
        })

    # Build rules
    rules = []

    merged_rule = {
        "_id": make_uuid()
    }

    for rule in extracted_json["rules"]:

        for key, value in rule.items():

            if key == "flag":
                merged_rule[
                    output_mapping["flag"]
                ] = value

            elif key in input_field_ids:

                merged_rule[
                    input_field_ids[key]
                ] = normalize_condition(value)

    # add outputs
    merged_rule[
        output_mapping["output"]
    ] = f"\"{extracted_json['schemeName']}\""

    merged_rule[
        output_mapping["documentsRequired"]
    ] = "\"" + ", ".join(
        extracted_json["documentsRequired"]
    ) + "\""

    merged_rule[
        output_mapping["description"]
    ] = f"\"{extracted_json['description']}\""

    rules.append(merged_rule)

    # fallback rule
    fallback_rule = {
        "_id": make_uuid()
    }

    for field_id in input_field_ids.values():
        fallback_rule[field_id] = ""

    fallback_rule[
        output_mapping["output"]
    ] = "\"Not Eligible\""

    fallback_rule[
        output_mapping["flag"]
    ] = "false"

    fallback_rule[
        output_mapping["documentsRequired"]
    ] = "\"\""

    fallback_rule[
        output_mapping["description"]
    ] = "\"\""

    rules.append(fallback_rule)

    gorules_json = {
        "contentType": "application/vnd.gorules.decision",

        "nodes": [

            {
                "id": input_node_id,
                "type": "inputNode",
                "position": {
                    "x": 75,
                    "y": 150
                },
                "name": "request"
            },

            {
                "id": output_node_id,
                "type": "outputNode",
                "position": {
                    "x": 1320,
                    "y": 135
                },
                "name": "response"
            },

            {
                "id": initial_node_id,
                "type": "functionNode",
                "position": {
                    "x": 395,
                    "y": 215,
                },
                "name": "initial",
                "content": INITIAL_FUNCTION
            },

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

        "edges": [

            {
                "id": make_uuid(),
                "sourceId": input_node_id,
                "type": "edge",
                "targetId": initial_node_id
            },

            {
                "id": make_uuid(),
                "sourceId": initial_node_id,
                "type": "edge",
                "targetId": decision_node_id
            },

            {
                "id": make_uuid(),
                "sourceId": decision_node_id,
                "type": "edge",
                "targetId": output_function_id
            },

            {
                "id": make_uuid(),
                "sourceId": output_function_id,
                "type": "edge",
                "targetId": output_node_id
            }
        ]
    }

    return gorules_json


# Example usage

extracted = {"schemeName": "PMMVY", "fields": ["age", "gender", "maritalStatus"], "rules": [{"age": "55", "flag": "true"}, {"gender": "female", "flag": "true"}, {"maritalStatus": "married", "flag": "true"}], "documentsRequired": ["Death Certificate", "Bank Passbook", "Ration Card"], "description": "Generated government scheme eligibility"}


result = transform_to_gorules(extracted)

print(json.dumps(result, indent=2))