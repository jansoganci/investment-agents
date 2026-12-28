"""Which way, for whom: computed from the accepted claims of one event, never stored and never written by a model.

Three bases, never mixed:
    reported     the post states the effect (a metric and how it moved)
    rule         a reported supply, inventory or demand driver gives price pressure on the commodity (the table below, approved
                 2026-12-27). A margin is never derived from an input's price: it has a direction only when a post reports it
    hypothesis   for groups only ("producers of copper"), from the price direction; never a company, never counted

Each row also says what kind of signal it is (`status`); only `confirmed` ones are counted, the others are kept apart:
    unsupported  the claim's passage does not support this entity (evidence.py); whatever else it says
    confirmed    a fact that happened            planned       decided or proposed, not happened
    forecast     expected, said or worded so     allegation    claimed, not established
    capacity     about capacity, not a volume    unconfirmed   the claim does not say it happened

A seen price move is not a driver and takes no part, and neither is a claim whose own words contradict its direction
(wording.CONTRADICTED). No evidence is "unknown" (no row), never "neutral"."""

from __future__ import annotations

from shared.radar.evidence import supported
from shared.radar.wording import CONTRADICTED

PRESSURE = {"supply_down": "positive", "inventory_down": "positive", "demand_up": "positive",
            "supply_up": "negative", "inventory_up": "negative", "demand_down": "negative"}
RULES_VERSION = 2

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


def status(claim: dict) -> str:
    """What kind of signal the claim is: the model's two fields, overruled by what the words of its passage say."""
    said = set(claim.get("reasons") or ())
    if claim["attribution"] == "allegation" or "allegation_wording" in said:
        return "allegation"
    if claim["attribution"] == "forecast" or claim["state"] == "forecast" or "forecast_wording" in said:
        return "forecast"
    if "capacity_wording" in said:
        return "capacity"
    if claim["state"] in ("planned", "proposed"):
        return "planned"
    return "confirmed" if claim["attribution"] == "fact" and claim["state"] == "happened" else "unconfirmed"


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


def impacts(claims: list[dict], version: int = RULES_VERSION) -> list[dict]:
    """[{entity, metric, direction, basis, status, confidence, claim_ids}], sorted. `version` 1 = the first rules, which
    counted every usable claim; only the replay asks for them, to show what changed."""
    found: dict = {}
    first = version == 1

    def add(entity, metric, direction, basis, claim, subject):
        kind = "confirmed" if first else status(claim) if supported(subject, claim.get("reasons")) else "unsupported"
        row = found.setdefault((entity, metric, basis, kind),
                               {"directions": set(), "confidence": "low", "claim_ids": set()})
        row["directions"].add(direction)
        row["claim_ids"].add(claim["id"])
        level = confidence(claim)
        if _RANK[level] > _RANK[row["confidence"]]:
            row["confidence"] = level

    for claim in filter(_usable, claims):
        if not first and CONTRADICTED & set(claim.get("reasons") or ()):
            continue
        for subject in claim["subjects"]:
            kind = subject["type"]
            if kind not in ("commodity", "company"):
                continue
            direct = subject["role"] in ("subject", "direct")
            metric, change = claim["metric"], claim["change"]
            if direct and metric and change and not (kind == "company" and metric == "price"):     # a share price is seen, not caused
                direction = _reported(kind, metric, change)
                if direction:
                    add(subject["key"], metric, direction, "reported", claim, subject)
            if direct and kind == "commodity" and claim["kind"] == "driver" and claim["effect"] in PRESSURE:
                add(subject["key"], "price", PRESSURE[claim["effect"]], "rule", claim, subject)

    rows = [{"entity": entity, "metric": metric, "basis": basis, "status": kind, "direction": combine(row["directions"]),
             "confidence": row["confidence"], "claim_ids": sorted(row["claim_ids"])}
            for (entity, metric, basis, kind), row in found.items()]
    rows += _hypotheses(rows)
    return sorted(rows, key=lambda r: (r["entity"], r["metric"], r["basis"], r["status"]))


def price_directions(rows: list[dict], kind: str = "confirmed") -> dict:
    """commodity key → the direction of its price from what was reported and what the rules give, for one kind of signal."""
    seen: dict = {}
    for row in rows:
        if (row["metric"] == "price" and row["basis"] in COUNTED and row["status"] == kind
                and row["entity"].startswith("commodity:")):
            seen.setdefault(row["entity"], []).append(row)
    return {entity: combine({r["direction"] for r in group}) for entity, group in seen.items()}


def _hypotheses(rows: list[dict]) -> list[dict]:
    out = []
    for entity, direction in price_directions(rows).items():
        if direction not in ("positive", "negative"):
            continue
        name = entity.split(":", 1)[1]
        ids = sorted({i for r in rows if r["entity"] == entity and r["metric"] == "price" and r["status"] == "confirmed"
                      for i in r["claim_ids"]})
        for group, metric, effect in ((f"group:producers:{name}", "selling_price", direction),
                                      (f"group:users:{name}", "input_cost", "negative" if direction == "positive" else "positive")):
            out.append({"entity": group, "metric": metric, "direction": effect, "basis": "hypothesis", "status": "confirmed",
                        "confidence": "low", "claim_ids": ids})
    return out
