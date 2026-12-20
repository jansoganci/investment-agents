"""Display-only company ratios. No price fetch, model call, scoring or missing-data writes."""
from copy import copy
from math import isfinite

from shared.sec import FORMS_ANNUAL, FORMS_QUARTER
from shared.sec.facts import Facts, matched_year, share_factor

HORIZONS = (1, 3, 5)
SERIES = ("gross_margin", "operating_margin", "net_margin", "fcf_margin",
          "capex_ocf", "interest_cover", "current_ratio", "capital_return",
          "capital_return_tangible", "dividend_payout", "stock_comp_revenue")
CHANGES = ("revenue", "gross", "eps", "fcf_per_share", "shares")
MISSING_REASONS = ("missing_input", "missing_stock_comp", "non_positive_base", "negative_end",
                   "non_positive_denominator", "insufficient_history", "split_unverified")


def _reason(row, key, code):
    """Only explain a missing value from its actual calculation inputs; never replace the value."""
    if row[key] is None and code is not None:
        row.setdefault("missing_reasons", {})[key] = code


def _fcf_reason(data):
    if data.get("fcf") is not None:
        return None
    if data.get("sbc") is None and data.get("ocf") is not None and data.get("capex") is not None:
        return "missing_stock_comp"
    return "missing_input"


def _ratio_reason(a, b):
    if a is None or b is None:
        return "missing_input"
    if b <= 0:
        return "non_positive_denominator"
    return None


def ratio(a, b):
    if a is None or b is None or b <= 0:
        return None
    result = a / b
    return result if isfinite(result) else None


def _view(facts, years, ttm=None, user=False):
    # Keep the legacy non-overlapping series, caches and missing-data queue untouched.
    v = copy(facts)
    v.annual_ends, v.ttm_end = years, ttm
    v.ends = years + ([ttm] if ttm else [])
    v._cache, v.misses, v.share_scales, v.share_issue = {}, [], {}, None
    if not user:
        v.user_values = {}  # this projection uses only filed company data
    return v


def _oldest_filing(v, item):
    """The earliest filing a period's revenue was read from: a last-4-quarters figure is built from three filings."""
    if item is None:
        return None
    if item.ttm:
        parts = v._ttm_parts(item.tag, v.currency)
        if parts:
            return min(p.filed for p in parts)
    return item.filed


def _inputs(v, end, splits=()):
    def get(name):
        item = v.annual(name).get(end)
        return item.value if item else None

    revenue_row = v.annual("revenue").get(end)
    rev, gross, cost = get("revenue"), get("gross"), get("cost")
    if gross is None and rev is not None and cost is not None:
        gross = rev - cost
    ocf, capex, sbc = get("op_cash"), get("capex"), get("stock_comp")
    fcf = None if None in (ocf, capex, sbc) else ocf - capex - sbc
    if end == v.ttm_end:
        basis, eps = v.trailing_per_share(splits)
    else:
        basis, eps = v.annual("shares").get(end), v.annual("eps").get(end)
        if eps and (not basis or basis.accn != eps.accn):
            eps = None
    return dict(revenue=rev, gross=gross, eps=eps.value if eps else None, net=get("net"), basis=basis,
                filed=_oldest_filing(v, revenue_row),
                ocf=ocf, capex=capex, sbc=sbc, fcf=fcf, shares=basis.value if basis else None)


def _returns(op, get, liquid, profit):
    assets, due = get("assets"), get("current_liabilities")
    tax = get("tax")
    if None in (op, assets, due, liquid, profit) or (profit > 0 and tax is None):
        return None, None, ("missing_input", "missing_input")
    # Same tax bounds and intangible hierarchy as measures.tangible_return.
    rate = min(max(tax / profit, 0), .35) if profit > 0 else .21
    capital = assets - due - liquid
    intangible = get("intangibles")
    if intangible is None:
        intangible = (get("intangibles_indefinite") or 0) + (get("intangibles_finite") or 0)
    tangible = capital - (get("goodwill") or 0) - intangible
    after_tax = op * (1 - rate)
    return ratio(after_tax, capital), ratio(after_tax, tangible), (_ratio_reason(after_tax, capital), _ratio_reason(after_tax, tangible))


def _period(v, end, data):
    def get(name):
        item = v.annual(name).get(end)
        return item.value if item else None

    rev, fcf = data["revenue"], data["fcf"]
    op, interest = get("operating"), get("interest")
    div = get("dividends")
    liquid = v.liquid().get(end)
    returns = _returns(op, get, liquid.value if liquid else None, v.comparison_pretax(end))
    tag = "AssetsCurrent" if v.taxonomy == "us-gaap" else "CurrentAssets"
    current = v._best(tag, v.currency, end, FORMS_QUARTER if end == v.ttm_end else FORMS_ANNUAL)
    row = dict(end=end, gross_margin=ratio(data["gross"], rev),
                operating_margin=ratio(op, rev), net_margin=ratio(data["net"], rev),
                fcf_margin=ratio(fcf, rev), capex_ocf=ratio(data["capex"], data["ocf"]),
                interest_cover=ratio(op, interest),
                current_ratio=ratio(current.value if current else None, get("current_liabilities")),
                capital_return=returns[0], capital_return_tangible=returns[1],
                dividend_payout=ratio(div, fcf), no_dividend=None if div is None else div == 0,
                stock_comp_revenue=ratio(data["sbc"], rev))
    fcf_reason = _fcf_reason(data)
    for key, a, b in (("gross_margin", data["gross"], rev), ("operating_margin", op, rev),
                      ("net_margin", data["net"], rev), ("fcf_margin", fcf, rev),
                      ("capex_ocf", data["capex"], data["ocf"]), ("interest_cover", op, interest),
                      ("current_ratio", current.value if current else None, get("current_liabilities")),
                      ("dividend_payout", div, fcf), ("stock_comp_revenue", data["sbc"], rev)):
        cause = (fcf_reason if key in ("fcf_margin", "dividend_payout") and fcf is None else
                 "missing_stock_comp" if key == "stock_comp_revenue" and data["sbc"] is None else _ratio_reason(a, b))
        _reason(row, key, cause)
    for key, cause in zip(("capital_return", "capital_return_tangible"), returns[2]):
        _reason(row, key, cause)
    return row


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
        rows[end] = _inputs(v, end, splits)
    return rows


def _growth(rows, end, n, restructured=()):
    start = matched_year(end, n, list(rows))
    out = dict.fromkeys(CHANGES)
    out.update(years=n, start=start)
    if not start or end not in rows:
        for key in CHANGES:
            _reason(out, key, "insufficient_history")
        return out
    a, b = rows[start], rows[end]
    # F-07: the base year was last filed before a spin-off (or an event the share counts cannot explain) and the end year after
    # it, so the two figures describe different companies. Withhold the growth; shares keep their own split logic.
    perimeter = bool(a.get("filed") and b.get("filed") and any(a["filed"] < d <= b["filed"] for d in restructured))
    if perimeter:
        out["reason"] = "perimeter_change"
    for key in ("revenue", "gross", "eps", "fcf_per_share"):
        if perimeter:
            break
        old, new = a.get(key), b.get(key)
        if old is not None and old > 0 and new is not None and new >= 0:
            out[key] = (new / old)**(1/n) - 1
        elif old is not None and old <= 0:
            _reason(out, key, "non_positive_base")
        elif new is not None and new < 0:
            _reason(out, key, "negative_end")
        else:
            causes = []
            for r in (a, b):
                if r.get(key) is not None:
                    continue
                if key in ("eps", "fcf_per_share") and (key == "eps" and r.get("_eps_split") or key == "fcf_per_share" and r.get("_shares_split")):
                    causes.append("split_unverified")
                elif key == "fcf_per_share" and _fcf_reason(r) == "missing_stock_comp":
                    causes.append("missing_stock_comp")
            _reason(out, key, causes[0] if causes else "missing_input")
    if a["shares"] and b["shares"]:
        out["shares"] = b["shares"] / a["shares"] - 1
    else:
        _reason(out, "shares", "split_unverified" if a.get("_shares_split") or b.get("_shares_split") else "missing_input")
    return out


def _align(rows, splits):
    ends = sorted(e for e, row in rows.items() if row["basis"])
    for i, (a, b) in enumerate(zip(ends, ends[1:])):
        factor = share_factor(rows[a]["basis"], rows[b]["basis"], splits)
        if factor == 1:
            continue
        for e in ends[:i+1]:
            r = rows[e]
            if factor is None:
                if r["shares"] is not None:
                    r["_shares_split"] = True
                if r["eps"] is not None:
                    r["_eps_split"] = True
                r["shares"] = r["eps"] = None
            elif r["shares"]:
                r["shares"] *= factor
                if r["eps"] is not None:
                    r["eps"] /= factor
    for r in rows.values():
        r["fcf_per_share"] = ratio(r["fcf"], r["shares"])


def comparison(facts: Facts, market):
    years = facts._annual_ends(limit=7)
    if not years:
        return None
    end = facts.ttm_end or years[-1]
    v = _view(facts, years, facts.ttm_end)
    splits = facts.share_splits(market.splits) or []
    data = {e: _inputs(v, e, splits) for e in v.ends}
    recent = [matched_year(years[-1], n, years) for n in reversed(range(5))]
    annual = [_period(v, y, data[y]) for y in recent if y]
    ttm = _period(v, end, data[end]) if v.ttm_end else None
    rows = _history(facts, years, splits) if ttm else data
    _align(rows, splits)
    classes = facts.classify_events(market.splits) if market.splits else {}
    # a verified distribution of another company's shares (not a 5 % stock dividend) changes what the figures describe
    restructured = sorted(d for d, ratio in market.splits or () if classes.get(d) == "distribution" and abs(ratio - 1) >= .06)
    growth = [_growth(rows, end, n, restructured) for n in HORIZONS]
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
    out = dict(annual=annual, ttm=ttm, growth=growth, conversion_3y=ratio(fcf, total("net")),
               conversion_ttm=ratio(data[end]["fcf"], data[end]["net"]) if ttm else None,
               debt_years=duration, debt_state=state)
    if None in three:
        fcf_cause = "insufficient_history"
    elif fcf is None:
        fcf_cause = ("missing_stock_comp" if any(_fcf_reason(data[y]) == "missing_stock_comp" for y in three)
                     else "missing_input")
    else:
        fcf_cause = None
    _reason(out, "conversion_3y", fcf_cause or _ratio_reason(fcf, total("net")))
    if ttm:
        _reason(out, "conversion_ttm", _fcf_reason(data[end]) or _ratio_reason(data[end]["fcf"], data[end]["net"]))
    if state is None:
        _reason(out, "debt_years", "missing_input" if not debt or not cash else
                fcf_cause or _ratio_reason(debt.value - cash.value, fcf / 3 if fcf is not None else None))
    return out


def displaced_year(facts, figures):
    """Retain the final annual ledger observations even when the scorer substitutes TTM."""
    if not facts.ttm_end or not facts.annual_ends:
        return {}
    v = _view(facts, facts.annual_ends)
    end = v.annual_ends[-1]
    series = {key: v.annual(key) for key in figures if key in v.syn}
    series.update(liquid=v.liquid(), debt=v.debt())
    return {key: values[end] for key, values in series.items() if end in values}


def valuation_fcf(facts: Facts) -> dict:
    """Adjusted free cash flow (operating cash − capex − stock comp) for the two valuation yields (owner decision 2026-12-18):
    `latest` = the last 4 quarters, else the last completed fiscal year; `average_3y` = the mean of the latest three
    consecutive completed fiscal years, never a TTM, never two years, a negative year kept. Figures I entered with /data count.
    The quality measures keep their own average (`free_cash.average_3y`)."""
    out = dict(latest=None, latest_end=None, latest_basis=None, average_3y=None, years=[], reasons=[])
    years = list(facts.annual_ends)
    if not years:
        out["reasons"].append("no_annual_figures")
        return out
    v = _view(facts, years, facts.ttm_end, user=True)

    def fcf(end):
        got = [v.annual(n).get(end) for n in ("op_cash", "capex", "stock_comp")]
        return None if None in got else got[0].value - got[1].value - got[2].value

    for end, basis in ((facts.ttm_end, "ttm"), (years[-1], "fy")):
        if end and (value := fcf(end)) is not None:
            out.update(latest=value, latest_end=end, latest_basis=basis)
            break
    else:
        out["reasons"].append("fcf_latest_missing")
    if out["latest_basis"] == "fy" and facts.ttm_end:
        out["reasons"].append("fcf_ttm_incomplete")
    three = [matched_year(years[-1], n, years) for n in range(3)]
    values = [fcf(y) if y else None for y in three]
    if None in values:
        out["reasons"].append("fcf_window_incomplete")
    else:
        out.update(average_3y=sum(values) / 3, years=sorted(three))
    return out
