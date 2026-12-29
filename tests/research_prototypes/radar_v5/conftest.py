import json
from pathlib import Path

import pytest

import research_prototypes.radar_v5 as package
from research_prototypes.radar_v5 import request, schema

SAMPLES = Path(package.__file__).parent / "samples"


def answer_of(label: dict) -> dict:
    """The record a perfect answer gives for a label: the first accepted form of every name, everything else empty."""
    first = lambda v: v.split("|")[0] if isinstance(v, str) else v                              # noqa: E731
    r = schema.blank(**{k: first(v) for k, v in label.items()})
    r["commodities"] = [{"name": first(c["name"]), "product": c.get("product"), "mention": c.get("mention", first(c["name"]))} for c in r["commodities"]]
    r["companies"] = [{"name": first(c["name"]), "mention": first(c["name"])} for c in r["companies"]]
    r["numbers"] = [{"unit": None, "currency": None, "qualifier": "exact", "means": "level", "period": None, **n} for n in r["numbers"]]
    r["source"] = r["source"] and {"person": None, "via": None, **{k: first(v) for k, v in r["source"].items()}}
    assert schema.problem(r, schema.RECORD) is None
    return r


def response_of(records: dict, finish: str = "tool_calls") -> dict:
    """DeepSeek's raw answer for {article id: records}."""
    text = json.dumps({"articles": [{"article": i, "records": r} for i, r in records.items()]}, ensure_ascii=False)
    return {"choices": [{"finish_reason": finish, "message": {"tool_calls": [{"type": "function", "function": {"name": request.TOOL, "arguments": text}}]}}]}


@pytest.fixture
def posts():
    return {p["id"]: p for p in json.loads((SAMPLES / "posts.json").read_text(encoding="utf-8"))}


@pytest.fixture
def labels():
    return {int(k): v for k, v in json.loads((SAMPLES / "labels.json").read_text(encoding="utf-8")).items()}


@pytest.fixture
def developments():
    return {int(k): v for k, v in json.loads((SAMPLES / "developments.json").read_text(encoding="utf-8")).items()}


@pytest.fixture
def perfect(labels):
    return {i: [answer_of(r) for r in records] for i, records in labels.items()}
