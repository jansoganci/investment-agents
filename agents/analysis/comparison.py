"""Display-only company ratios. No price fetch, model call, scoring or missing-data writes."""
from copy import copy
from datetime import date, timedelta
from math import isfinite

from shared.sec import FORMS_ANNUAL, FORMS_QUARTER
from shared.sec.facts import Facts, matched_year
from agents.analysis.measures import SPLIT_RATIOS

HORIZONS = (1, 3, 5)
SERIES = ("gross_margin", "operating_margin", "net_margin", "fcf_margin",
          "capex_ocf", "interest_cover", "current_ratio", "capital_return",
          "capital_return_tangible", "dividend_payout", "stock_comp_revenue")
CHANGES = ("revenue", "gross", "eps", "fcf_per_share", "shares")


def ratio(a, b):
    if a is None or b is None or b <= 0:
        return None
    result = a / b
    return result if isfinite(result) else None


def _view(facts, years, ttm=None):
    # Keep the legacy non-overlapping series, caches and missing-data queue untouched.
    v = copy(facts)
    v.annual_ends, v.ttm_end = years, ttm
    v.ends = years + ([ttm] if ttm else [])
    v._cache, v.misses, v.share_scales, v.share_issue = {}, [], {}, None
    v.user_values = {}  # this projection uses only filed company data
    return v


def _inputs(v, end):
    def get(name):
        item = v.annual(name).get(end)
        return item.value if item else None

    rev, gross, cost = get("revenue"), get("gross"), get("cost")
    if gross is None and rev is not None and cost is not None:
        gross = rev - cost
    ocf, capex, sbc = get("op_cash"), get("capex"), get("stock_comp")
    fcf = None if None in (ocf, capex, sbc) else ocf - capex - sbc
    return dict(revenue=rev, gross=gross, eps=get("eps"), net=get("net"),
                ocf=ocf, capex=capex, sbc=sbc, fcf=fcf, shares=get("shares"))


def _returns(op, get, liquid):
    assets, due = get("assets"), get("current_liabilities")
    profit, tax = get("pretax"), get("tax")
    if None in (op, assets, due, liquid, profit) or (profit > 0 and tax is None):
        return None, None
    # Same tax bounds and intangible hierarchy as measures.tangible_return.
    rate = min(max(tax / profit, 0), .35) if profit > 0 else .21
    capital = assets - due - liquid
    intangible = get("intangibles")
    if intangible is None:
        intangible = (get("intangibles_indefinite") or 0) + (get("intangibles_finite") or 0)
    tangible = capital - (get("goodwill") or 0) - intangible
    after_tax = op * (1 - rate)
    return ratio(after_tax, capital), ratio(after_tax, tangible)


def _period(v, end, data):
    def get(name):
        item = v.annual(name).get(end)
        return item.value if item else None

    rev, fcf = data["revenue"], data["fcf"]
    op, interest = get("operating"), get("interest")
    div = get("dividends")
    liquid = v.liquid().get(end)
    returns = _returns(op, get, liquid.value if liquid else None)
    tag = "AssetsCurrent" if v.taxonomy == "us-gaap" else "CurrentAssets"
    current = v._best(tag, v.currency, end, FORMS_QUARTER if end == v.ttm_end else FORMS_ANNUAL)
    return dict(end=end, gross_margin=ratio(data["gross"], rev),
                operating_margin=ratio(op, rev), net_margin=ratio(data["net"], rev),
                fcf_margin=ratio(fcf, rev), capex_ocf=ratio(data["capex"], data["ocf"]),
                interest_cover=ratio(op, interest),
                current_ratio=ratio(current.value if current else None, get("current_liabilities")),
                capital_return=returns[0], capital_return_tangible=returns[1],
                dividend_payout=ratio(div, fcf), no_dividend=None if div is None else div == 0,
                stock_comp_revenue=ratio(data["sbc"], rev))


def _weighted_shares(v, splits):
    """Rebuild a 12-month average from share-days. Never substitute a single quarter."""
    end = v.ttm_end
    fy = v.annual_ends[-1]
    prior = matched_year(fy, 1, v.annual_ends)
    if not prior:
        return None
    start = (date.fromisoformat(fy) + timedelta(days=1)).isoformat()
    prev_start = (date.fromisoformat(prior) + timedelta(days=1)).isoformat()
    prev_end = (date.fromisoformat(end) - (date.fromisoformat(fy) - date.fromisoformat(prior))).isoformat()
    annual = v.annual("shares").get(fy)
    if not annual or not annual.start:
        return None
    for tag in v.syn["shares"]:
        now = v._best(tag, "shares", end, FORMS_QUARTER, start=start)
        old = v._best(tag, "shares", prev_end, FORMS_QUARTER, start=prev_start)
        if not now or not old:
            continue
        if any(prev_start <= day <= end for day, _ in splits):
            return None  # avoid mixing restated and pre-split YTD values
        values = [annual.value, now.value * (v._share_scale(now) or 1), old.value * (v._share_scale(old) or 1)]
        if min(values) <= 0 or max(values) >= 2 * min(values):
            return None
        days = [(date.fromisoformat(x.end) - date.fromisoformat(x.start)).days + 1
                for x in (annual, now, old)]
        span = days[0] + days[1] - days[2]
        if 350 <= span <= 380:
            return (values[0]*days[0] + values[1]*days[1] - values[2]*days[2]) / span
    return None


def _history(facts, years, splits):
    """Same-quarter historical TTM endpoints, including the extra FY needed for year five."""
    rows = {}
    ends = {r["end"] for tag in facts.syn["revenue"] + facts.syn["net"] + facts.syn["op_cash"]
                for r in facts._rows(tag, facts.currency) if r.get("form") in FORMS_QUARTER and "start" in r}
    for n in range(6):
        base = matched_year(years[-1], n, years)
        if not base or not matched_year(base, 1, years):
            continue
        end = facts.ttm_end if not n else matched_year(facts.ttm_end, n, sorted(ends))
        if not end:
            continue
        v = _view(facts, [y for y in years if y <= base], end)
        row = _inputs(v, end)
        row["shares"] = _weighted_shares(v, splits)
        if any(base < day <= end for day, _ in splits):
            row["eps"] = None
        rows[end] = row
    return rows


def _growth(rows, end, n, splits):
    start = matched_year(end, n, list(rows))
    out = dict.fromkeys(CHANGES)
    out.update(years=n, start=start)
    if not start or end not in rows:
        return out
    a, b = rows[start], rows[end]
    for key in ("revenue", "gross", "eps", "fcf_per_share"):
        if key == "eps" and not (a["shares"] and b["shares"]) and any(start < d <= end for d, _ in splits):
            continue
        old, new = a.get(key), b.get(key)
        if old is not None and old > 0 and new is not None and new >= 0:
            out[key] = (new / old)**(1/n) - 1
    if a["shares"] and b["shares"]:
        out["shares"] = b["shares"] / a["shares"] - 1
    return out


def _align(rows, splits):
    # Only correct visible discontinuities corroborated by an actual split.
    ends = sorted(e for e, r in rows.items() if r["shares"] and r["shares"] > 0)
    for i, (a, b) in enumerate(zip(ends, ends[1:])):
        change = rows[b]["shares"] / rows[a]["shares"]
        if change >= 100 or change <= .01:
            for r in rows.values():
                r["shares"] = r["eps"] = None
            return
        candidates = [k for factor in SPLIT_RATIOS for k in (factor, 1/factor) if abs(change/k - 1) < .06]
        if not candidates:
            continue
        k = candidates[0]
        confirmed = any(abs(f/k - 1) < .06 and a < d <= (date.fromisoformat(b) + timedelta(days=370)).isoformat()
                        for d, f in splits)
        for e in ends[:i+1]:
            r = rows[e]
            if not confirmed:
                r["shares"] = r["eps"] = None
            elif r["shares"]:
                r["shares"] *= k
                if r["eps"] is not None:
                    r["eps"] /= k
    for r in rows.values():
        r["fcf_per_share"] = ratio(r["fcf"], r["shares"])


def comparison(facts: Facts, market):
    years = facts._annual_ends(limit=7)
    if not years:
        return None
    end = facts.ttm_end or years[-1]
    v = _view(facts, years, facts.ttm_end)
    data = {e: _inputs(v, e) for e in v.ends}
    recent = [matched_year(years[-1], n, years) for n in reversed(range(5))]
    annual = [_period(v, y, data[y]) for y in recent if y]
    ttm = _period(v, end, data[end]) if v.ttm_end else None
    splits = market.splits or []
    rows = _history(facts, years, splits) if ttm else data
    _align(rows, splits)
    growth = [_growth(rows, end, n, splits) for n in HORIZONS]
    three = [matched_year(years[-1], n, years) for n in range(3)]

    def total(key):
        vals = [data.get(y, {}).get(key) for y in three]
        return sum(vals) if None not in vals else None

    fcf = total("fcf")
    debt, cash = v.debt().get(end), v.liquid().get(end)
    state, duration = None, None
    if debt and cash:
        net = debt.value - cash.value
        if net < 0:
            state = "net_cash"
        elif fcf is not None and fcf < 0:
            state = "negative_fcf"
        elif fcf:
            duration = ratio(net, fcf / 3)
    return dict(annual=annual, ttm=ttm, growth=growth, conversion_3y=ratio(fcf, total("net")),
                conversion_ttm=ratio(data[end]["fcf"], data[end]["net"]) if ttm else None,
                debt_years=duration, debt_state=state)


def displaced_year(facts, figures):
    """Retain the final annual ledger observations even when the scorer substitutes TTM."""
    if not facts.ttm_end or not facts.annual_ends:
        return {}
    v = _view(facts, facts.annual_ends)
    end = v.annual_ends[-1]
    series = {key: v.annual(key) for key in figures if key in v.syn}
    series.update(liquid=v.liquid(), debt=v.debt())
    return {key: values[end] for key, values in series.items() if end in values}
