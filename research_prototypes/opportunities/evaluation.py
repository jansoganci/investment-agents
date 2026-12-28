"""What happened 3, 6, 12 and 24 months later, without look-ahead.

The decision is the frozen snapshot, never recomputed with today's data or rules. The entry price is the first close AFTER the
decision day; a horizon that has not passed is `not_matured`; a price that stops is reported as `series_stopped`, never dropped.
Every entry is measured, watched and archived too: what was left out is the control group. Price, economics and margins are
reported apart. Small samples show counts, no rate."""

from __future__ import annotations

from calendar import monthrange
from datetime import date

from research_prototypes.opportunities import challenge
from research_prototypes.opportunities.pipeline import digest
from research_prototypes.opportunities.world import World, day, rules as load_rules


def add_months(d: date, months: int) -> date:
    year, month = divmod(d.month - 1 + months, 12)
    year, month = d.year + year, month + 1
    return date(year, month, min(d.day, monthrange(year, month)[1]))


def _entry_point(series: list, as_of: str, gap: int) -> tuple | None:
    after = next(((d, c) for d, c in series if d > as_of), None)
    return after if after and (day(after[0]) - day(as_of)).days <= gap else None


def _move(series: list, start: str, end: str) -> float | None:
    first = [c for d, c in series if d <= start]
    last = [c for d, c in series if d <= end]
    return last[-1] / first[-1] - 1 if first and last else None


def price_outcome(world: World, symbol: str, benchmark: str, as_of: str, months: int, eval_date: str, rules: dict) -> dict:
    target = add_months(day(as_of), months).isoformat()
    if target > eval_date:
        return {"state": "not_matured", "target": target}
    gap = rules["eval_max_price_gap_days"]
    series = [p for p in world.prices.get(symbol, []) if p[0] <= target]
    entry = _entry_point(series, as_of, gap)
    if not entry:
        return {"state": "no_entry_price", "target": target}
    path = [c for d, c in series if d >= entry[0]]
    end_day, end = series[-1]
    # a series that stops early is a delisting or a data gap: reported with its last price, never silently dropped
    state = "measured" if (day(target) - day(end_day)).days <= gap else "series_stopped"
    absolute = end / entry[1] - 1
    base = _move(world.prices.get(benchmark, []), entry[0], end_day)
    peak, drawdown = path[0], 0.0
    for close in path:
        peak = max(peak, close)
        drawdown = min(drawdown, close / peak - 1)
    return {"state": state, "target": target, "entry": entry[0], "exit": end_day, "return": absolute, "benchmark": base,
            "excess": None if base is None else absolute - base, "max_drawdown": drawdown}


def thesis_outcome(world: World, entry: dict, as_of: str, months: int, eval_date: str, max_age: int) -> str:
    target = add_months(day(as_of), months).isoformat()
    if target > eval_date:
        return "not_matured"
    seen = [o for o in world.observations if o["published_at"] <= target]
    states = [challenge.invalidation_state(c, seen, target, max_age) for c in entry["invalidation"]]
    if "triggered" in states:
        return "broken"
    if not states or "no_data" in states:
        return "unknown"
    return "held" if all(s == "expired" for s in states) else "still_open"


def margin_outcome(world: World, company: str | None, as_of: str, months: int, eval_date: str) -> dict:
    """The reported margin change between what was known at the decision and what was published by the horizon."""
    target = add_months(day(as_of), months).isoformat()
    if not company:
        return {"state": "not_a_company"}
    if target > eval_date:
        return {"state": "not_matured"}
    for metric in ("ebit_margin", "gross_margin"):
        rows = sorted((f for f in world.facts if f["company"] == company and f["metric"] == metric),
                      key=lambda f: (f["period"], f["published_at"]))
        old = [f for f in rows if f["published_at"] <= as_of]
        new = [f for f in rows if as_of < f["published_at"] <= target and old and f["period"] > old[-1]["period"]
               and f["scope"] == old[-1]["scope"]]
        if old and new:
            return {"state": "measured", "metric": metric, "from": old[-1]["period"], "to": new[-1]["period"],
                    "change_pp": (new[-1]["value"] - old[-1]["value"]) * 100}
    return {"state": "no_data"}


def evaluate(world: World, snapshot: dict, eval_date: str, rules: dict | None = None) -> list[dict]:
    """One row per entry, candidate and horizon."""
    rules = rules or load_rules()
    if digest(snapshot) != snapshot["digest"]:
        raise ValueError("the snapshot was changed after it was written")
    as_of, out = snapshot["as_of"], []
    for entry in snapshot["entries"]:
        for months in rules["eval_horizons_months"]:
            thesis = thesis_outcome(world, entry, as_of, months, eval_date, rules["observation_max_age_days"])
            commodity = price_outcome(world, entry["asset_symbol"], entry["basket"], as_of, months, eval_date, rules)
            for c in entry["candidates"]:
                price = price_outcome(world, c["vehicle"], c["benchmark"], as_of, months, eval_date, rules)
                directions = set(c["directions"].values())
                matched = None
                if len(directions) == 1 and directions <= {"positive", "negative"} and price.get("excess") is not None:
                    matched = (price["excess"] > 0) == (directions == {"positive"})
                out.append({"development": entry["development"], "bucket": entry["bucket"], "vehicle": c["vehicle"],
                            "months": months, "price": price, "commodity": commodity, "thesis": thesis,
                            "margin": margin_outcome(world, c["company"], as_of, months, eval_date),
                            "direction_matched": matched})
    return out


def summarize(rows: list, rules: dict | None = None) -> list[dict]:
    """Per bucket and horizon, three tracks kept apart: price direction, thesis (economics), reported margin. Candidates of one
    event move together, so events are counted, and a rate is shown only from `eval_min_sample` events on."""
    rules = rules or load_rules()
    groups: dict = {}
    for r in rows:
        g = groups.setdefault((r["bucket"], r["months"]), {"rows": 0, "judged": 0, "matched": 0, "series_stopped": 0,
                                                           "margins": 0, "events": set(), "thesis": {}})
        g["rows"] += 1
        g["series_stopped"] += r["price"]["state"] == "series_stopped"
        g["margins"] += r["margin"]["state"] == "measured"
        g["thesis"][r["development"]] = r["thesis"]
        if r["direction_matched"] is not None:
            g["judged"] += 1
            g["matched"] += r["direction_matched"]
            g["events"].add(r["development"])
    out = []
    for (bucket, months), g in sorted(groups.items()):
        judged_events = len(g.pop("events"))
        states = list(g.pop("thesis").values())
        enough = judged_events >= rules["eval_min_sample"]
        out.append({"bucket": bucket, "months": months, **g, "developments": judged_events,
                    "thesis": {s: states.count(s) for s in sorted(set(states))},
                    "rate": g["matched"] / g["judged"] if enough and g["judged"] else None})
    return out
