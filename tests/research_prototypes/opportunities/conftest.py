import copy

import pytest

from research_prototypes.opportunities import pipeline, world

WEEK = "2030-03-10"


@pytest.fixture(scope="session")
def base_world():
    return world.load()


@pytest.fixture
def data(base_world):
    """A private copy a test may change."""
    return copy.deepcopy(base_world)


@pytest.fixture
def rules():
    return world.rules()


@pytest.fixture
def run(data):
    def _run(as_of=WEEK, previous=None, **changes):
        return pipeline.week(data, as_of, previous, rules={**world.rules(), **changes} if changes else None)
    return _run


@pytest.fixture
def by_id():
    return lambda week: {a["id"]: a for items in week["buckets"].values() for a in items}


def evidence(eid, development, when="2030-03-01", attribution="fact", state="happened", effect="supply_down", cls="primary",
             figures=(), **extra):
    return {"id": eid, "development": development, "published_at": when, "source": "test", "source_class": cls, "claim": "test",
            "attribution": attribution, "state": state, "effect": effect,
            "figures": [{"name": n, "value": v, "unit": u} for n, v, u in figures], **extra}


@pytest.fixture
def make_evidence():
    return evidence
