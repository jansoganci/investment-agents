"""Which way, for whom: computed from the accepted claims of one event, never stored and never written by a model.

Three bases, never mixed:
    reported     the post states the effect (a metric and how it moved)
    rule         a reported supply, inventory or demand driver gives price pressure on the commodity (the table below, approved
                 2026-12-27). A margin is never derived from an input's price: it has a direction only when a post reports it
    hypothesis   for groups only ("producers of copper"), from the price direction; never a company, never counted

A seen price move is not a driver and takes no part. No evidence is "unknown" (no row), never "neutral"."""

from __future__ import annotations

PRESSURE = {"supply_down": "positive", "inventory_down": "positive", "demand_up": "positive",
            "supply_up": "negative", "inventory_up": "negative", "demand_down": "negative"}
RULES_VERSION = 1

GOOD_FOR_COMPANY = {"supply_volume", "demand_volume", "selling_price", "margin", "revenue"}
BAD_FOR_COMPANY = {"input_cost"}
COUNTED = ("reported", "rule")
_RANK = {"low": 0, "medium": 1, "high": 2}


def confidence(claim: dict) -> str:
    """A rule, not a model's opinion of itself."""
    if (claim["verdict"] == "flagged" or claim["attribution"] in ("forecast", "allegation", "opinion")
            or claim["state"] == "forecast" or not claim["source_name"]):
        return "low"
    if claim["state"] in ("planned", "proposed"):
        return "medium"
    return "high" if claim["source_class"] == "primary" and claim["state"] == "happened" else "medium"


def _reported(subject_type: str, metric: str, change: str) -> str | None:
    """The effect on the subject of a reported movement, or None when it says nothing about which way."""
    if change == "unchanged":
        return "neutral"
    if change == "mixed":
        return "mixed"
    if change not in ("up", "down"):
        return None
    if subject_type == "commodity":
        return "positive" if change == "up" else "negative"          # the metric's own movement
    if metric in GOOD_FOR_COMPANY:
        return "positive" if change == "up" else "negative"
    if metric in BAD_FOR_COMPANY:
        return "negative" if change == "up" else "positive"
    return None                                                      # a company's inventory or capex: unknown


def combine(directions: set) -> str:
    if "mixed" in directions or {"positive", "negative"} <= directions:
        return "mixed"
    for value in ("positive", "negative", "neutral"):
        if value in directions:
            return value
    return "unknown"


def _usable(claim: dict) -> bool:
    return claim["verdict"] != "rejected" and claim["kind"] not in ("observation", "opinion") and claim["attribution"] != "opinion"


def impacts(claims: list[dict]) -> list[dict]:
    """[{entity, metric, direction, basis, confidence, claim_ids}], sorted."""
    found: dict = {}

    def add(entity, metric, direction, basis, claim):
        row = found.setdefault((entity, metric, basis), {"directions": set(), "confidence": "low", "claim_ids": set()})
        row["directions"].add(direction)
        row["claim_ids"].add(claim["id"])
        level = confidence(claim)
        if _RANK[level] > _RANK[row["confidence"]]:
            row["confidence"] = level

    for claim in filter(_usable, claims):
        for subject in claim["subjects"]:
            kind = subject["type"]
            if kind not in ("commodity", "company"):
                continue
            direct = subject["role"] in ("subject", "direct")
            metric, change = claim["metric"], claim["change"]
            if direct and metric and change and not (kind == "company" and metric == "price"):     # a share price is seen, not caused
                direction = _reported(kind, metric, change)
                if direction:
                    add(subject["key"], metric, direction, "reported", claim)
            if direct and kind == "commodity" and claim["kind"] == "driver" and claim["effect"] in PRESSURE:
                add(subject["key"], "price", PRESSURE[claim["effect"]], "rule", claim)

    rows = [{"entity": entity, "metric": metric, "basis": basis, "direction": combine(row["directions"]),
             "confidence": row["confidence"], "claim_ids": sorted(row["claim_ids"])}
            for (entity, metric, basis), row in found.items()]
    rows += _hypotheses(rows)
    return sorted(rows, key=lambda r: (r["entity"], r["metric"], r["basis"]))


def price_directions(rows: list[dict]) -> dict:
    """commodity key → the direction of its price from what was reported and what the rules give."""
    seen: dict = {}
    for row in rows:
        if row["metric"] == "price" and row["basis"] in COUNTED and row["entity"].startswith("commodity:"):
            seen.setdefault(row["entity"], []).append(row)
    return {entity: combine({r["direction"] for r in group}) for entity, group in seen.items()}


def _hypotheses(rows: list[dict]) -> list[dict]:
    out = []
    for entity, direction in price_directions(rows).items():
        if direction not in ("positive", "negative"):
            continue
        name = entity.split(":", 1)[1]
        ids = sorted({i for r in rows if r["entity"] == entity and r["metric"] == "price" for i in r["claim_ids"]})
        for group, metric, effect in ((f"group:producers:{name}", "selling_price", direction),
                                      (f"group:users:{name}", "input_cost", "negative" if direction == "positive" else "positive")):
            out.append({"entity": group, "metric": metric, "direction": effect, "basis": "hypothesis", "confidence": "low",
                        "claim_ids": ids})
    return out
