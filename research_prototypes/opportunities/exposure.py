"""What a company's numbers must say before anyone estimates what a development means for it.

A figure is used only with a source, a period and a scope. A missing figure is named, never filled in. The one calculation is
plain arithmetic on a SCENARIO price move (not a forecast), and only when every figure it needs is there and of one scope."""

from __future__ import annotations

from dataclasses import dataclass, field

from research_prototypes.opportunities.world import View

# role → {question of the brief: the figure that answers it}
NEEDS = {
    "producer": {"revenue exposure": "revenue_share", "production exposure": "production_volume",
                 "margin sensitivity": "ebit_margin", "cost position": "unit_cost", "hedging": "hedged_share",
                 "capital expenditure": "capex_need"},
    "consumer": {"input-cost exposure": "input_cost_share", "cost base": "cogs_to_revenue", "hedging": "hedged_share",
                 "pricing power": "pass_through", "inventory": "inventory_months"},
    "supplier": {"revenue exposure": "segment_revenue_share", "order book": "order_backlog",
                 "production exposure": "capacity_utilisation", "capital expenditure": "capex_need"},
    "substitute": {"revenue exposure": "revenue_share", "production exposure": "capacity_utilisation",
                   "capital expenditure": "capex_need"},
}
NEEDS["affected_producer"] = NEEDS["competitor"] = NEEDS["producer"]
# without this figure nothing can be said about size for that role
CORE = {"producer": "revenue_share", "affected_producer": "revenue_share", "competitor": "revenue_share",
        "consumer": "input_cost_share", "supplier": "segment_revenue_share", "substitute": "revenue_share"}


@dataclass
class Exposure:
    company: str
    role: str
    known: dict = field(default_factory=dict)        # metric → fact
    missing: list = field(default_factory=list)      # (question, metric)
    estimates: list = field(default_factory=list)    # {text, value, unit, inputs, caveats}
    refused: list = field(default_factory=list)      # why a calculation was not made


def _latest(view: View, company: str, asset: str, metric: str) -> dict | None:
    """The newest fact about this metric; a fact about another asset is not a fact about this one."""
    found = [f for f in view.facts if f["company"] == company and f["metric"] == metric and f.get("asset") in (None, asset)]
    return max(found, key=lambda f: (f["period"], f["published_at"]), default=None)


def _comparable(facts: list) -> bool:
    """One scope and one period: a segment figure or another year does not mix with a consolidated one of this year."""
    return len({(f["scope"], f["period"]) for f in facts}) == 1


def assess(view: View, company: str, role: str, asset: str, direction: str, rules: dict) -> Exposure:
    out = Exposure(company, role)
    for question, metric in NEEDS[role].items():
        fact = _latest(view, company, asset, metric)
        if fact:
            out.known[metric] = fact
        else:
            out.missing.append((question, metric))
    if direction not in ("positive", "negative"):
        out.refused.append("mixed_direction")
        return out
    shock = rules["sensitivity_shock"]
    if role in ("producer", "competitor"):
        _producer(out, direction, shock)
    elif role == "consumer":
        _consumer(out, direction, shock)
    else:
        out.refused.append("no_price_arithmetic")
    return out


def _producer(out: Exposure, direction: str, shock: float) -> None:
    share, hedged, margin = (out.known.get(m) for m in ("revenue_share", "hedged_share", "ebit_margin"))
    if not share:
        out.refused.append("revenue_exposure_unknown")
        return
    used = [f for f in (share, hedged) if f]
    if not _comparable(used):
        out.refused.append("scope_or_period_mismatch")
        return
    caveats = ["scenario", "volumes_and_costs_held"]
    change = share["value"] * shock * (1 - (hedged["value"] if hedged else 0))
    if not hedged:
        caveats.append("before_hedging")
    sign = 1 if direction == "positive" else -1
    out.estimates.append({"metric": "revenue_change", "value": sign * change, "unit": "share", "shock": sign * shock,
                          "inputs": [f["id"] for f in used], "caveats": caveats})
    if margin and _comparable([share, margin]):
        m, d = margin["value"], sign * change
        out.estimates.append({"metric": "ebit_margin_change_pp", "value": ((m + d) / (1 + d) - m) * 100, "unit": "pp",
                              "shock": sign * shock, "inputs": [f["id"] for f in used] + [margin["id"]], "caveats": caveats})


def _consumer(out: Exposure, direction: str, shock: float) -> None:
    share, cogs = out.known.get("input_cost_share"), out.known.get("cogs_to_revenue")
    if not share or not cogs:
        out.refused.append("input_share_or_cost_base_unknown")
        return
    hedged, passed = out.known.get("hedged_share"), out.known.get("pass_through")
    stock = out.known.get("inventory_months")                   # stock bought earlier delays the effect; it does not remove it
    used = [f for f in (share, cogs, hedged, passed, stock) if f]
    if not _comparable(used):
        out.refused.append("scope_or_period_mismatch")
        return
    # direction is the company's: negative = the input got dearer
    sign = -1 if direction == "negative" else 1
    caveats = ["scenario", "volumes_held"]
    cost = share["value"] * cogs["value"] * shock * (1 - (hedged["value"] if hedged else 0))
    if not hedged:
        caveats.append("before_hedging")
    if passed:
        cost *= 1 - passed["value"]
    else:
        caveats.append("before_pass_through")
    out.estimates.append({"metric": "gross_margin_change_pp", "value": sign * cost * 100, "unit": "pp", "shock": -sign * shock,
                          "inputs": [f["id"] for f in used], "caveats": caveats,
                          "lag_months": stock["value"] if stock else None})
