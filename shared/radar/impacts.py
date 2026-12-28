"""Which way, for whom: computed from the accepted claims of one event, never stored and never written by a model.

Four bases, never mixed:
    reported     the post states the effect (a metric and how it moved)
    observed     a commodity's price move the post saw (extract.v3 claims only; it drives nothing)
    rule         a reported supply, demand or inventory driver gives price pressure on the commodity (the table below, approved
                 2026-12-27); `via` says which of the three. A margin is never derived from an input's price
    hypothesis   for groups only ("producers of copper"), from one price column; never a company, never counted

A commodity's price signals are kept in separate columns and are NEVER put into one direction (DECISIONS.md, 2026-12-28):
    observed · supply_pressure · demand_pressure · inventory_pressure · forecast · hypothesis

Each row also says what kind of signal it is (`status`); only `confirmed` ones are counted, the others are kept apart:
    unsupported  the claim does not support this entity (evidence.py, mention.py); whatever else it says
    unlisted     a name that is in no list        unverified   a company code cannot tell apart yet
    hypothesis   concluded, not said              allegation   claimed, not established
    forecast     expected, said or worded so      capacity     about capacity, not a volume
    planned      decided or proposed              confirmed    a fact that happened
    unconfirmed  the claim does not say it happened

A claim whose own words contradict its direction takes no part (wording.CONTRADICTED). No evidence is "unknown" (no row),
never "neutral"."""

from __future__ import annotations

from shared.radar.evidence import supported
from shared.radar.wording import CONTRADICTED, observed_wording

PRESSURE = {"supply_down": "positive", "inventory_down": "positive", "demand_up": "positive",
            "supply_up": "negative", "inventory_up": "negative", "demand_down": "negative"}
RULES_VERSION = 3
DRIVERS = ("supply", "demand", "inventory")                  # the families of PRESSURE
SIGNALS = ("observed", "supply_pressure", "demand_pressure", "inventory_pressure", "forecast", "hypothesis")

GOOD_FOR_COMPANY = {"supply_volume", "demand_volume", "selling_price", "margin", "revenue"}
BAD_FOR_COMPANY = {"input_cost"}
COUNTED = ("reported", "observed", "rule")
_RANK = {"low": 0, "medium": 1, "high": 2}


def confidence(claim: dict) -> str:
    """A rule, not a model's opinion of itself."""
    if (claim["verdict"] == "flagged" or claim["attribution"] in ("forecast", "allegation", "opinion")
            or claim["state"] == "forecast" or not claim["source_name"] or status(claim) in ("forecast", "allegation")):
        return "low"
    if claim["state"] in ("planned", "proposed"):
        return "medium"
    return "high" if claim["source_class"] == "primary" and claim["state"] == "happened" else "medium"


def status(claim: dict) -> str:
    """What kind of signal the claim is: the model's own fields, overruled by what the words of its passage say."""
    # the wording of a price observation is read here too: claims stored before that check carry no reason for it
    said = set(claim.get("reasons") or ()) | set(observed_wording(claim))
    if claim.get("reading") == "inferred":
        return "hypothesis"
    if claim["attribution"] == "allegation" or "allegation_wording" in said:
        return "allegation"
    if claim["attribution"] == "forecast" or claim["state"] == "forecast" or "forecast_wording" in said:
        return "forecast"
    if claim["metric"] == "capacity" or "capacity_wording" in said:
        return "capacity"
    if claim["state"] in ("planned", "proposed"):
        return "planned"
    return "confirmed" if claim["attribution"] == "fact" and claim["state"] == "happened" else "unconfirmed"


def _subject_status(claim: dict, subject: dict) -> str:
    """The claim's kind of signal, unless this subject cannot be counted at all."""
    if not supported(subject, claim.get("reasons")):
        return "unsupported"
    if subject.get("counted") is False:
        return "unlisted" if subject.get("listed") is False else "unverified"
    return status(claim)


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
    return claim["verdict"] != "rejected" and claim["kind"] != "opinion" and claim["attribution"] != "opinion"


def _seen_price(claim: dict) -> bool:
    """A price move an extract.v3 claim saw. Earlier claims keep what they counted: their observations take no part."""
    return bool(claim.get("reading")) and claim["kind"] == "observation" and claim["metric"] == "price"


def impacts(claims: list[dict], version: int = RULES_VERSION) -> list[dict]:
    """[{entity, metric, direction, basis, via, status, confidence, claim_ids}], sorted. `version` 1 = the first rules, which
    counted every usable claim; only the replay asks for them, to show what changed."""
    found: dict = {}
    first = version == 1

    def add(entity, metric, direction, basis, via, claim, subject):
        kind = "confirmed" if first else _subject_status(claim, subject)
        row = found.setdefault((entity, metric, basis, via, kind),
                               {"directions": set(), "confidence": "low", "claim_ids": set()})
        row["directions"].add(direction)
        row["claim_ids"].add(claim["id"])
        level = confidence(claim)
        if _RANK[level] > _RANK[row["confidence"]]:
            row["confidence"] = level

    for claim in filter(_usable, claims):
        seen = claim["kind"] == "observation"
        if seen and (first or not _seen_price(claim)):
            continue
        if not first and CONTRADICTED & set(claim.get("reasons") or ()):
            continue
        for subject in claim["subjects"]:
            kind = subject["type"]
            if kind not in ("commodity", "company") or (seen and kind != "commodity"):
                continue
            direct = subject["role"] in ("subject", "direct")
            metric, change = claim["metric"], claim["change"]
            if direct and metric and change and not (kind == "company" and metric == "price"):     # a share price is seen, not caused
                direction = _reported(kind, metric, change)
                if direction:
                    add(subject["key"], metric, direction, "observed" if seen else "reported", None, claim, subject)
            if direct and kind == "commodity" and claim["kind"] == "driver" and claim["effect"] in PRESSURE:
                add(subject["key"], "price", PRESSURE[claim["effect"]], "rule", claim["effect"].rsplit("_", 1)[0], claim,
                    subject)

    rows = [{"entity": entity, "metric": metric, "basis": basis, "via": via, "status": kind,
             "direction": combine(row["directions"]), "confidence": row["confidence"], "claim_ids": sorted(row["claim_ids"])}
            for (entity, metric, basis, via, kind), row in found.items()]
    rows += _hypotheses(rows)
    return sorted(rows, key=lambda r: (r["entity"], r["metric"], r["basis"], r["via"] or "", r["status"]))


def column(row: dict) -> str | None:
    """Which price column a row belongs to; None for every other row (kept and shown, in no column)."""
    if row["metric"] != "price" or not row["entity"].startswith("commodity:"):
        return None
    if row["status"] in ("forecast", "hypothesis"):
        return row["status"]
    if row["status"] != "confirmed":
        return None
    return f"{row['via']}_pressure" if row["basis"] == "rule" else "observed"


def price_signals(rows: list[dict]) -> dict[str, dict[str, str]]:
    """commodity key → {column: direction}. Rows are put together only within one column; there is no overall direction."""
    seen: dict = {}
    for row in rows:
        if (name := column(row)) is not None:
            seen.setdefault(row["entity"], {}).setdefault(name, set()).add(row["direction"])
    return {entity: {name: combine(found[name]) for name in SIGNALS if name in found} for entity, found in seen.items()}


def _hypotheses(rows: list[dict]) -> list[dict]:
    """What a confirmed column would mean for groups, one column at a time (`via`). A seen move means nothing by itself."""
    found: dict = {}
    for row in rows:
        name = column(row)
        if name in (None, "forecast", "hypothesis") or row["basis"] == "observed":
            continue
        found.setdefault((row["entity"], name), []).append(row)
    out = []
    for (entity, via), group in found.items():
        direction = combine({r["direction"] for r in group})
        if direction not in ("positive", "negative"):
            continue
        name = entity.split(":", 1)[1]
        ids = sorted({i for r in group for i in r["claim_ids"]})
        for who, metric, effect in ((f"group:producers:{name}", "selling_price", direction),
                                    (f"group:users:{name}", "input_cost", "negative" if direction == "positive" else "positive")):
            out.append({"entity": who, "metric": metric, "direction": effect, "basis": "hypothesis", "via": via,
                        "status": "hypothesis", "confidence": "low", "claim_ids": ids})
    return out
