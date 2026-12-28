"""Which way, for whom: computed from the accepted claims of one event, never stored and never written by a model.

Four bases, never mixed:
    reported     the post states the effect (a metric and how it moved)
    observed     a commodity's price move the post saw (extract.v3 claims only; it drives nothing)
    rule         a reported supply, demand or inventory driver gives price pressure on the commodity (the table below, approved
                 2026-12-27); `via` says which of the three. A margin is never derived from an input's price
    hypothesis   for groups only ("producers of copper"), from one price column; never a company, never counted

A commodity's price signals are kept in separate columns and are NEVER put into one direction (DECISIONS.md, 2026-12-28):
    observed · supply_pressure · demand_pressure · inventory_pressure · forecast · hypothesis

extract.v4 adds three things, all from fields of the claim:
    whose measure  a subject that is only `exposed` (reached through a mechanism) gets no reported movement, and a driver gives
                   it a hypothesis, never a count; one that is only named (`context`) gets nothing
    product        a measure about a subtype, input or derivative is never carried to the asset: `narrow`, not counted, in no
                   column and with no inference
    scope          claims about different markets, products or comparison periods that point different ways stay in separate
                   rows (`scope`); they are never combined into "mixed"

Each row also says what kind of signal it is (`status`); only `confirmed` ones are counted, the others are kept apart:
    unsupported  the claim does not support this entity (evidence.py, mention.py); whatever else it says
    unlisted     a name that is in no list        unverified   a company code cannot tell apart yet
    hypothesis   concluded, not said              allegation   claimed, not established
    forecast     expected, said or worded so      capacity     about capacity, not a volume
    planned      decided or proposed              confirmed    a fact that happened
    narrow       about a subtype, input or derivative of the asset
    unconfirmed  the claim does not say it happened

A claim whose own words contradict its direction takes no part (wording.CONTRADICTED). No evidence is "unknown" (no row),
never "neutral"."""

from __future__ import annotations

from shared.radar import aliases, extract
from shared.radar.evidence import supported
from shared.radar.wording import CONTRADICTED, observed_wording

PRESSURE = {"supply_down": "positive", "inventory_down": "positive", "demand_up": "positive",
            "supply_up": "negative", "inventory_up": "negative", "demand_down": "negative"}
RULES_VERSION = 4
DRIVERS = ("supply", "demand", "inventory")                  # the families of PRESSURE
SIGNALS = ("observed", "supply_pressure", "demand_pressure", "inventory_pressure", "forecast", "hypothesis")

GOOD_FOR_COMPANY = {"supply_volume", "demand_volume", "selling_price", "margin", "revenue"}
BAD_FOR_COMPANY = {"input_cost"}
COUNTED = ("reported", "observed", "rule")
_RANK = {"low": 0, "medium": 1, "high": 2}


def own(subject: dict) -> bool:
    """Is the claim's change this subject's own measure? Claims before extract.v4 do not say: every subject counts."""
    return subject.get("affects") in (None, "own")


def market(claim: dict) -> str | None:
    """The market the measure is about, one way of writing it; None when unsaid or the whole world."""
    name = " ".join((claim.get("market") or "").split()).lower()
    if name in ("", "global", "world", "worldwide"):
        return None
    return aliases.group("region", name)[0] or name


def scope(claim: dict) -> str | None:
    """What the measure is limited to: product, market, comparison. None when the claim says none of them."""
    compared = claim.get("compared_to")
    parts = (" ".join((claim.get("product") or "").split()).lower(), market(claim),
             compared and compared != "other" and f"vs {compared.replace('_', ' ')}")
    return " · ".join(filter(None, parts)) or None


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
    found = status(claim) if own(subject) else "hypothesis"
    # a subtype, input or derivative says nothing about the asset itself: no count, no forecast, no inference for it
    if subject["type"] == "commodity" and claim.get("product") and found in ("confirmed", "forecast", "hypothesis"):
        return "narrow"
    return found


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
    """[{entity, metric, direction, basis, via, status, scope, confidence, claim_ids}], sorted. `scope` is None unless claims of
    different scope point different ways. `version` 1 = the first rules, which counted every usable claim; only the replay asks
    for them, to show what changed."""
    found: dict = {}
    first = version == 1

    def add(entity, metric, direction, basis, via, claim, subject):
        kind = "confirmed" if first else _subject_status(claim, subject)
        apart = direction if not first and claim.get("compared_to") == extract.UNSTATED else None
        found.setdefault((entity, metric, basis, via, kind), []).append(
            (None if first else scope(claim), direction, confidence(claim) if first or own(subject) else "low", claim["id"],
             apart))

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
            if not first and subject.get("affects") == "context":
                continue
            mine = first or own(subject)
            direct = subject["role"] in ("subject", "direct")
            metric, change = claim["metric"], claim["change"]
            if direct and mine and metric and change and not (kind == "company" and metric == "price"):  # a share price is seen
                direction = _reported(kind, metric, change)
                if direction:
                    add(subject["key"], metric, direction, "observed" if seen else "reported", None, claim, subject)
            if direct and kind == "commodity" and claim["kind"] == "driver" and claim["effect"] in PRESSURE:
                add(subject["key"], "price", PRESSURE[claim["effect"]], "rule", claim["effect"].rsplit("_", 1)[0], claim,
                    subject)

    rows = [{"entity": entity, "metric": metric, "basis": basis, "via": via, "status": kind, **part}
            for (entity, metric, basis, via, kind), items in found.items() for part in _parts(items)]
    rows += _hypotheses(rows)
    return sorted(rows, key=lambda r: (r["entity"], r["metric"], r["basis"], r["via"] or "", r["status"], r["scope"] or ""))


def _parts(items: list[tuple]) -> list[dict]:
    """One row's claims (scope, direction, confidence, id, apart): one row when every scope points the same way, else one a
    scope. Periods of unknown length are not known to be one period: their directions are never combined."""
    by_scope: dict = {}
    for item in items:
        by_scope.setdefault((item[0], item[4]), []).append(item)
    directions = {combine({i[1] for i in group}) for group in by_scope.values()}
    if len(directions) == 1:
        by_scope = {next(iter(by_scope)) if len(by_scope) == 1 else (None, None): items}
    return [{"scope": name, "direction": combine({i[1] for i in group}),
             "confidence": max((i[2] for i in group), key=_RANK.get), "claim_ids": sorted({i[3] for i in group})}
            for (name, _), group in by_scope.items()]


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
    """commodity key → {column: direction}. Rows are put together only within one column; there is no overall direction. Rows
    kept apart by their scope are listed under "key @ scope"."""
    seen: dict = {}
    for row in rows:
        if (name := column(row)) is not None:
            entity = row["entity"] + (f" @ {row['scope']}" if row.get("scope") else "")
            seen.setdefault(entity, {}).setdefault(name, set()).add(row["direction"])
    return {entity: {name: combine(found[name]) for name in SIGNALS if name in found} for entity, found in seen.items()}


def _hypotheses(rows: list[dict]) -> list[dict]:
    """What a confirmed column would mean for groups, one column at a time (`via`). A seen move means nothing by itself."""
    found: dict = {}
    for row in rows:
        name = column(row)
        if name in (None, "forecast", "hypothesis") or row["basis"] == "observed":
            continue
        found.setdefault((row["entity"], name, row.get("scope")), []).append(row)
    out = []
    for (entity, via, limited), group in found.items():
        direction = combine({r["direction"] for r in group})
        if direction not in ("positive", "negative"):
            continue
        name = entity.split(":", 1)[1]
        ids = sorted({i for r in group for i in r["claim_ids"]})
        for who, metric, effect in ((f"group:producers:{name}", "selling_price", direction),
                                    (f"group:users:{name}", "input_cost", "negative" if direction == "positive" else "positive")):
            out.append({"entity": who, "metric": metric, "direction": effect, "basis": "hypothesis", "via": via,
                        "status": "hypothesis", "scope": limited, "confidence": "low", "claim_ids": ids})
    return out
