"""The synthetic world and the only door to it: `View(world, as_of)`.

Everything the pipeline reads goes through a View, which holds only what was published on or before the cutoff day. That is the
look-ahead guard: there is no other path from the data to a decision. Evaluation is the one reader of the full World."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
# the sign a relation gives to the direction arriving at it. `competes` = sells the same thing as whoever caused the change
# (e.g. a foreign steelmaker facing an export surge): a falling price hurts it, a rising one helps.
RELATIONS = {"produces": 1, "consumes": -1, "supplies": 1, "substitutes": 1, "competes": 1, "drives_demand": 1, "member": 1}
SHARES = {"revenue_share", "segment_revenue_share", "overlap_revenue_share", "input_cost_share", "cogs_to_revenue",
          "hedged_share", "pass_through", "capacity_utilisation"}      # a value outside 0..1 is refused


# Copied from `shared/radar/impacts.py` (PRESSURE, status): importing that module loads the AI clients, which this prototype must
# not do. A test compares the two on the fields `main` knows. `reading: inferred` and `metric: capacity` follow extract.v3 (PR
# #84, not merged), so that its claims would already be kept apart.
PRESSURE = {"supply_down": "positive", "inventory_down": "positive", "demand_up": "positive",
            "supply_up": "negative", "inventory_up": "negative", "demand_down": "negative"}


def claim_status(claim: dict) -> str:
    """confirmed · planned · forecast · allegation · capacity · unconfirmed, as the Radar names them."""
    said = set(claim.get("reasons") or ())
    if claim.get("reading") == "inferred":
        return "hypothesis"
    if claim["attribution"] == "allegation" or "allegation_wording" in said:
        return "allegation"
    if claim["attribution"] == "forecast" or claim["state"] == "forecast" or "forecast_wording" in said:
        return "forecast"
    if claim.get("metric") == "capacity" or "capacity_wording" in said:
        return "capacity"
    if claim["state"] in ("planned", "proposed"):
        return "planned"
    return "confirmed" if claim["attribution"] == "fact" and claim["state"] == "happened" else "unconfirmed"


def rules() -> dict:
    return json.loads((HERE / "rules.json").read_text(encoding="utf-8"))


def day(text: str) -> date:
    return date.fromisoformat(text)


def close_on(series: list, when: str, gap: int) -> tuple | None:
    """The last (day, close) on or before `when`, or None when there is none or it is more than `gap` days older."""
    found = next((p for p in reversed(series) if p[0] <= when), None)
    return found if found and (day(when) - day(found[0])).days <= gap else None


@dataclass
class World:
    developments: list
    evidence: list
    nodes: dict            # id → {label, symbol?}
    edges: list
    companies: dict
    facts: list
    vehicles: list
    observations: list
    prices: dict           # symbol → [[day, close], ...] ascending
    basket: str            # the broad commodity basket a price move is compared with
    market: str            # the equity market benchmark


def load(folder: Path | None = None) -> World:
    folder = folder or HERE / "data"
    data = json.loads((folder / "world.json").read_text(encoding="utf-8"))
    prices = json.loads((folder / "prices.json").read_text(encoding="utf-8"))
    world = World(prices=prices, **data)
    validate(world)
    return world


def validate(world: World) -> None:
    """A broken fixture stops the run: a silent gap would read like a missing fact."""
    def unique(rows, what):
        ids = [r["id"] for r in rows]
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate {what} id")
        return set(ids)

    developments = unique(world.developments, "development")
    evidence = unique(world.evidence, "evidence")
    unique(world.vehicles, "vehicle")
    for item in world.evidence:
        day(item["published_at"])
        if item["development"] not in developments:
            raise ValueError(f"{item['id']}: unknown development")
    for edge in world.edges:
        if edge["relation"] not in RELATIONS:
            raise ValueError(f"unknown relation {edge['relation']}")
        for end in (edge["from"], edge["to"]):
            if end not in world.nodes and end not in world.companies:
                raise ValueError(f"unknown node {end}")
        if edge.get("evidence") is not None and not edge.get("known_from"):
            raise ValueError(f"a documented edge needs known_from: {edge['from']} → {edge['to']}")
    for fact in world.facts:
        day(fact["published_at"])
        if fact["company"] not in world.companies:
            raise ValueError(f"fact of an unknown company {fact['company']}")
        if fact["metric"] in SHARES and not 0 <= fact["value"] <= 1:
            raise ValueError(f"{fact['company']} {fact['metric']}: a share must be between 0 and 1")
    for symbol, series in world.prices.items():
        days = [d for d, _ in series]
        if days != sorted(set(days)) or any(close <= 0 for _, close in series):
            raise ValueError(f"{symbol}: prices must be ascending and positive")
    if evidence & developments:
        raise ValueError("an id is used twice")


class View:
    """The world as it was known at the end of `as_of`."""

    def __init__(self, world: World, as_of: str):
        cutoff = day(as_of)
        self.as_of = as_of
        self._world = world
        self.nodes, self.companies, self.vehicles = world.nodes, world.companies, world.vehicles
        self.basket, self.market = world.basket, world.market
        self.evidence = [{**e, "status": claim_status(e)} for e in world.evidence if day(e["published_at"]) <= cutoff]
        seen = {e["development"] for e in self.evidence if e.get("effect") and e.get("role") != "baseline"}
        self.developments = [d for d in world.developments if d["id"] in seen]
        # an edge documented later is still a possible link, but not a documented one yet
        self.edges = [e if not e.get("evidence") or day(e["known_from"]) <= cutoff else {**e, "evidence": None}
                      for e in world.edges]
        self.facts = [f for f in world.facts if day(f["published_at"]) <= cutoff]
        self.observations = [o for o in world.observations if day(o["published_at"]) <= cutoff]

    def evidence_of(self, development: str) -> list:
        return sorted((e for e in self.evidence if e["development"] == development), key=lambda e: (e["published_at"], e["id"]))

    def series(self, symbol: str | None) -> list:
        return [p for p in self._world.prices.get(symbol, []) if p[0] <= self.as_of]

    def move(self, symbol: str | None, since: str, gap: int) -> float | None:
        """From the last close BEFORE `since` to the last close known at the cutoff. None (unknown, never zero) when either
        close is missing or more than `gap` days older than its endpoint, or nothing has traded since `since`."""
        series = self.series(symbol)
        start = close_on([p for p in series if p[0] < since], since, gap)
        end = close_on(series, self.as_of, gap)
        return end[1] / start[1] - 1 if start and end and end[0] >= since else None
