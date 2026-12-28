"""Try to break the thesis before believing it. Deterministic: rules and recorded data only.

A later phase may add an independent reader (another model that sees the claims and their evidence, not the writer's
reasoning, and answers pass / fail / not_found). It could add doubts; it could never remove one raised here."""

from __future__ import annotations

from datetime import timedelta

from research_prototypes.opportunities.significance import first_report
from research_prototypes.opportunities.world import View, day

# What else could explain it → the data that would tell the two apart. `basket` is checked by code when prices exist.
ALTERNATIVES = {
    "supply": [("broad_market", "basket"), ("supply_response", "production_and_inventories"),
               ("demand_weakness", "orders_and_consumption")],
    "demand": [("broad_market", "basket"), ("double_ordering", "cancellations"), ("capacity_wave", "announced_capacity"),
               ("capex_cut", "buyer_guidance")],
    "inventory": [("relocation", "total_stocks"), ("broad_market", "basket")],
}
_OPS = {">": lambda a, b: a > b, "<": lambda a, b: a < b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b,
        "==": lambda a, b: a == b}


def invalidation_state(condition: dict, observations: list, as_of: str, max_age: int) -> str:
    """triggered · holding (seen, not met) · no_data · expired (the date passed and, looked at close to it, it had not happened).
    Silence is not proof: without an observation in the last `max_age` days before the date the answer is no_data."""
    seen = [o for o in observations if o["metric"] == condition["metric"] and o["date"] <= min(as_of, condition["by"])]
    if any(_OPS[condition["op"]](o["value"], condition["threshold"]) for o in seen):
        return "triggered"
    if day(as_of) > day(condition["by"]):
        late = day(condition["by"]) - timedelta(days=max_age)
        return "expired" if any(day(o["date"]) >= late for o in seen) else "no_data"
    return "holding" if seen else "no_data"


def alternatives(view: View, families: list, evidence: list, symbol: str | None, rules: dict) -> list[dict]:
    since = first_report(evidence) or view.as_of
    out, done = [], set()
    for family in families:
        for key, needs in ALTERNATIVES[family]:
            if key in done:
                continue
            done.add(key)
            row = {"key": key, "state": "unchecked", "needs": needs}
            if needs == "basket":
                fresh = rules["max_price_gap_days"]
                move, base = view.move(symbol, since, fresh), view.move(view.basket, since, fresh)
                if move is not None and base is not None:
                    gap = abs(move) - abs(base)
                    row["state"] = "plausible" if gap < rules["basket_explains_gap"] else "not_enough"
                    row["measured"] = {"move": move, "basket": base, "since": since}
            out.append(row)
    return out


def review(view: View, development: dict, evidence: list, families: list, symbol: str | None, gaps: list, testable: bool,
           rules: dict) -> dict:
    """`testable`: materiality is known and at least one documented company has its core exposure figure."""
    conditions = [{**c, "state": invalidation_state(c, view.observations, view.as_of, rules["observation_max_age_days"])}
                  for c in development.get("invalidation", ())]
    against = [e for e in evidence if e.get("contradicts")]
    others = alternatives(view, families, evidence, symbol, rules)
    if any(c["state"] == "triggered" for c in conditions):
        verdict = "broken"
    elif any(e["status"] == "confirmed" for e in against) or any(a["state"] == "plausible" for a in others):
        verdict = "weakened"
    elif not testable:
        verdict = "untested"
    else:
        verdict = "standing"
    next_review = (day(view.as_of) + timedelta(days=rules["review_after_days"])).isoformat()
    ahead = sorted(c["by"] for c in conditions if view.as_of < c["by"])
    return {"verdict": verdict, "alternatives": others, "against": against, "missing": gaps, "invalidation": conditions,
            "review_on": min([next_review, *ahead])}
