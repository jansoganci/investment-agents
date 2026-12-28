"""Six questions about a development. No score and no weights: each answer is a word, the data behind it and its evidence.

"unknown" is an answer. Missing data never becomes "no" and never becomes a default."""

from __future__ import annotations

from dataclasses import dataclass, field

from research_prototypes.opportunities.world import PRESSURE, View, day


@dataclass
class Answer:
    value: str
    code: str                                  # why this value; the report turns it into words
    evidence: list = field(default_factory=list)
    data: dict = field(default_factory=dict)


def drivers(evidence: list) -> tuple[list, str]:
    """(the evidence that says something moved, its basis). Confirmed facts first; else a decision announced by a primary
    source; else a forecast, which can only ever be watched."""
    moving = [e for e in evidence if e.get("effect") in PRESSURE and not e.get("contradicts")]
    for basis, keep in (("confirmed", lambda e: e["status"] == "confirmed"),
                        ("announced", lambda e: e["status"] == "planned" and e["source_class"] == "primary"),
                        ("forecast", lambda e: e["status"] == "forecast")):
        found = [e for e in moving if keep(e)]
        if found:
            return found, basis
    return [], "none"


def pressures(evidence: list) -> dict[str, str]:
    """family (supply / demand / inventory) → positive | negative | mixed. Families are never netted into one direction."""
    used, _ = drivers(evidence)
    found: dict = {}
    for item in used:
        found.setdefault(item["effect"].rsplit("_", 1)[0], set()).add(PRESSURE[item["effect"]])
    return {family: next(iter(seen)) if len(seen) == 1 else "mixed" for family, seen in sorted(found.items())}


def _figures(evidence: list, name: str) -> list[tuple[dict, dict]]:
    return [(e, f) for e in evidence for f in e.get("figures", ()) if f["name"] == name]


def first_report(evidence: list) -> str | None:
    """The day the development itself was first reported: background figures (market size, a baseline) do not start the clock."""
    moving = [e for e in evidence if e.get("effect") and not e.get("contradicts")]
    return min((e["published_at"] for e in moving or [x for x in evidence if x.get("role") != "baseline"]), default=None)


def first_report(evidence: list) -> str | None:
    """The day the development itself was first reported: background figures (market size, a baseline) do not start the clock."""
    moving = [e for e in evidence if e.get("effect") and not e.get("contradicts")]
    return min((e["published_at"] for e in moving or [x for x in evidence if x.get("role") != "baseline"]), default=None)


def changed(evidence: list) -> Answer:
    used, basis = drivers(evidence)
    ids = [e["id"] for e in used]
    if basis == "confirmed":
        return Answer("yes", "fact_happened", ids)
    if basis == "announced":
        return Answer("announced", "decided_by_primary_source", ids)
    if basis == "forecast" or any(e["status"] == "forecast" and e.get("role") != "baseline" for e in evidence):
        return Answer("forecast_only", "only_expectation", ids)
    said = sorted({e["status"] for e in evidence if e.get("effect")})
    return Answer("no", "nothing_happened_or_decided", [e["id"] for e in evidence], {"statuses": said})


def material(evidence: list, rules: dict) -> tuple[Answer, float | None]:
    """The share of the market concerned = affected / market, only with both figures in the same unit. The newest of each."""
    affected, market = _figures(evidence, "affected_volume"), _figures(evidence, "market_volume")
    if not affected or not market:
        return Answer("unknown", "no_affected_volume" if not affected else "no_market_volume"), None
    (a_item, a), (m_item, m) = affected[-1], market[-1]
    ids = [a_item["id"], m_item["id"]]
    if a["unit"] != m["unit"] or m["value"] <= 0:
        return Answer("unknown", "units_differ", ids, {"affected_unit": a["unit"], "market_unit": m["unit"]}), None
    share = a["value"] / m["value"]
    data = {"affected": a["value"], "market": m["value"], "unit": a["unit"], "share": share,
            "limit": rules["materiality_min_share"], "volume_status": a_item["status"]}
    return Answer("yes" if share >= rules["materiality_min_share"] else "no", "share_of_market", ids, data), share


def duration(evidence: list, rules: dict) -> Answer:
    found = _figures(evidence, "duration_months")
    if not found:
        return Answer("unknown", "no_source_for_duration")
    item, figure = found[-1]
    kind = "structural" if figure["value"] >= rules["structural_min_months"] else "temporary"
    return Answer(kind, "months", [item["id"]], {"months": figure["value"], "status": item["status"]})


def expectation(evidence: list) -> Answer:
    """What was expected BEFORE: only a baseline published before the first thing that changed counts."""
    used, _ = drivers(evidence)
    first = min((day(e["published_at"]) for e in used), default=None)
    before = [e for e in evidence if e.get("role") == "baseline" and first and day(e["published_at"]) < first]
    if not before:
        return Answer("unknown", "no_earlier_expectation")
    item = before[-1]
    return Answer("expected" if item["expects_change"] else "not_expected", "baseline", [item["id"]], {"claim": item["claim"]})


def priced_in(view: View, evidence: list, symbols: list, rules: dict) -> Answer:
    """How far prices have already moved since the first report, against a benchmark. A move is not proof that the
    information is priced in, and no move is not proof that it is not.

    Every watched pair needs both prices, fresh at both ends. With one missing or stale the answer is unknown, because the
    unseen series may be the one that moved; only a large move already seen still stands. `asset` stands for a development
    whose own asset has no traded price."""
    since = first_report(evidence)
    if not since:
        return Answer("unknown", "no_price_history")
    fresh = rules["max_price_gap_days"]
    moves, missing = [], set()
    for symbol, benchmark in symbols:
        move, base = view.move(symbol, since, fresh), view.move(benchmark, since, fresh)
        if move is None:
            missing.add(symbol or "asset")
        if base is None:
            missing.add(benchmark or "benchmark")
        if move is not None and base is not None:
            moves.append((abs(move - base), symbol, move, base))
    top = max(moves, default=None)
    large = bool(top) and top[0] >= rules["priced_large_move"]
    if not top or (missing and not large):
        return Answer("unknown", "stale_or_missing_price", data={"missing": sorted(missing)})
    gap, symbol, move, base = top
    data = {"symbol": symbol, "move": move, "benchmark": base, "since": since, "series": len(moves), "missing": sorted(missing)}
    if large:
        return Answer("large_move", "price_move", data=data)
    if gap >= rules["priced_partly_move"]:
        return Answer("some_move", "price_move", data=data)
    return Answer("little_move", "price_move", data=data)


def testable(development: dict) -> Answer:
    good = [c for c in development.get("invalidation", ())
            if all(c.get(k) not in (None, "") for k in ("metric", "op", "threshold", "by"))]
    if not good:
        return Answer("no", "no_invalidation_condition")
    return Answer("yes", "invalidation_conditions", data={"count": len(good)})
