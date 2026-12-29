"""The 20 fields of a record, as one JSON schema that DeepSeek's strict mode accepts.

Every field must be present in an answer; none except the first four has to be filled. What a post does not say is null or an
empty list. The same schema serves one post and five posts a call, so a comparison changes nothing but the number of posts."""

from __future__ import annotations

from research_prototypes.radar_v5 import metrics
from shared.radar import aliases

VERSION = 5
FORM = 2                         # what stands inside the 20 fields: 1 = the first trial, whose numbers had no `qualifier`
CATEGORY = ("price", "inventory", "production", "capacity", "trade", "demand", "cost", "policy", "labour", "incident", "results",
            "deal", "macro", "analyst_view", "other")
MOVEMENT = ("rises", "falls", "unchanged", "starts", "stops", "stays_stopped", "resumes", "continues")
STATUS = ("happened", "planned", "proposed", "forecast", "claimed", "opinion", "unclear")
COMPARED = ("previous_day", "previous_week", "previous_month", "previous_quarter", "year_earlier", "previous_period", "year_to_date",
            "past_peak_or_low", "forecast", "plan", "other")
MEANS = ("level", "change", "total", "limit", "previous", "probability", "other")
QUALIFIER = ("exact", "about", "greater_than", "less_than", "at_least", "at_most")
ALWAYS = ("event", "category", "what", "status")           # the only fields that are never empty
CAN_BE_UNCERTAIN = ("metric", "movement", "status", "commodities", "companies", "places", "sector", "facility", "market", "start_date",
                    "end_date", "compared", "numbers", "stated_cause", "source")

TEXT = {"type": "string"}


def _one_of(values) -> dict:
    return {"type": "string", "enum": list(values)}


def _or_null(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


def _list(items: dict) -> dict:
    return {"type": "array", "items": items}


def _object(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


RECORD = _object(
    event={"type": "integer"},                                                       # records of one development share a number
    category=_one_of(CATEGORY),
    metric=_or_null(_one_of(metrics.NAMES)),
    what=TEXT,
    movement=_or_null(_one_of(MOVEMENT)),
    status=_one_of(STATUS),
    commodities=_list(_object(name=TEXT, product=_or_null(TEXT), mention=TEXT)),
    companies=_list(_object(name=TEXT, mention=TEXT)),
    places=_list(TEXT),
    sector=_or_null(_one_of(aliases.SECTORS)),
    facility=_or_null(TEXT),
    market=_or_null(TEXT),
    start_date=_or_null(TEXT),
    end_date=_or_null(TEXT),
    compared=_or_null(_object(to=_one_of(COMPARED), words=TEXT)),
    numbers=_list(_object(value=TEXT, unit=_or_null(TEXT), currency=_or_null(TEXT), qualifier=_one_of(QUALIFIER),
                          means=_one_of(MEANS), period=_or_null(TEXT))),
    stated_cause=_or_null(TEXT),
    source=_or_null(_object(name=TEXT, person=_or_null(TEXT), via=_or_null(TEXT))),  # whose information, forecast or view it is
    evidence=_list(TEXT),
    uncertain=_list(_one_of(CAN_BE_UNCERTAIN)),
)
FIELDS = tuple(RECORD["properties"])
ARTICLE = _object(article={"type": "integer"}, records=_list(RECORD))
ANSWER = _object(articles=_list(ARTICLE))


def blank(**filled) -> dict:
    """A record with only these fields filled; the rest as empty as the schema allows."""
    if strange := set(filled) - set(FIELDS):
        raise ValueError(f"no such field: {sorted(strange)}")
    empty = {name: [] if RECORD["properties"][name].get("type") == "array" else None for name in FIELDS}
    return {**empty, "event": 1, "category": "other", "what": "", "status": "happened", **filled}


def problem(value, schema: dict = ANSWER, where: str = "answer") -> str | None:
    """The first place where a value breaks the schema, or None."""
    if "anyOf" in schema:
        found = [problem(value, option, where) for option in schema["anyOf"]]
        return None if None in found else found[0]
    kind = schema["type"]
    if kind == "null":
        return None if value is None else f"{where}: not null"
    if kind == "object":
        if not isinstance(value, dict):
            return f"{where}: not an object"
        if set(value) != set(schema["properties"]):
            return f"{where}: missing {sorted(set(schema['properties']) - set(value))}, unknown {sorted(set(value) - set(schema['properties']))}"
        return next((p for k, v in value.items() if (p := problem(v, schema["properties"][k], f"{where}.{k}"))), None)
    if kind == "array":
        if not isinstance(value, list):
            return f"{where}: not a list"
        return next((p for i, v in enumerate(value) if (p := problem(v, schema["items"], f"{where}[{i}]"))), None)
    if type(value) is not {"string": str, "integer": int}[kind]:
        return f"{where}: not a {kind}"
    return f"{where}: {value!r} is not in the list" if "enum" in schema and value not in schema["enum"] else None


def strict_problem(schema: dict, where: str = "schema") -> str | None:
    """What DeepSeek's strict mode would refuse (api-docs.deepseek.com, guides/tool_calls): every property required, no additional
    properties, no length limits. None = nothing found; the real service has not been asked."""
    if "anyOf" in schema:
        return next((p for s in schema["anyOf"] if (p := strict_problem(s, where))), None)
    if bad := {"minLength", "maxLength", "minItems", "maxItems"} & set(schema):
        return f"{where}: {sorted(bad)} not supported"
    if schema["type"] == "object":
        if set(schema["required"]) != set(schema["properties"]) or schema["additionalProperties"] is not False:
            return f"{where}: every property must be required and nothing else allowed"
        return next((p for k, s in schema["properties"].items() if (p := strict_problem(s, f"{where}.{k}"))), None)
    if schema["type"] == "array":
        return strict_problem(schema["items"], f"{where}[]")
    return None if schema["type"] in ("string", "integer", "null") else f"{where}: type {schema['type']}"
