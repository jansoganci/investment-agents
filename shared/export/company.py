"""Project a fundamental record into closed, company-only data. No Markdown, AI prose or user fields."""
from __future__ import annotations

import math
from datetime import date

from agents.analysis.valuation import REASONS as _REASONS
from shared.export import allowlist

REASONS = tuple(_REASONS)
PEG_REASONS = ("missing_eps", "non_positive_eps_base", "negative_eps_end", "growth_not_positive",
               "insufficient_history", "split_unverified", "no_positive_pe")

MEASURES = ("revenue_growth_3y", "margin_stability", "operating_margin", "capital_return", "cash_conversion",
            "interest_cover", "debt_years", "share_count", "gross_profit_growth", "cash_runway",
            "debt", "dividend_cover", "capital_intensity", "capital_return_tangible")
RATIOS = ("pe", "peg", "lynch_dividend_ratio", "fcf_yield", "fcf_yield_latest")
AMOUNTS = ("value", "average_3y", "stock_comp")
FORMS = ("10-K", "10-Q", "20-F", "40-F", "6-K", "10-K/A", "10-Q/A", "20-F/A")
CURRENCIES = ("USD", "EUR", "GBP", "CAD", "JPY", "CNY", "HKD", "KRW", "TWD", "BRL", "AUD", "CHF", "INR", "SEK", "NOK", "DKK")
MOATS = ("brand", "switching_cost", "network", "cost_advantage", "scale", "licence", "technology", "none")
EVIDENCE = ("shown", "claimed", "none")
CUSTOMERS = ("consumers", "businesses", "governments", "mixed")
MARKS = ("good", "mid", "weak")
FLAGS = ("borderline", "capex_rising", "data_check", "fcf_falling", "finance_arm", "one_off", "stale_data")


def number(v):
    return v if type(v) in (float, int) and abs(v) < 1e100 and math.isfinite(v) else None


def obj(v):
    return v if isinstance(v, dict) else {}


def choice(v, allowed):
    return v if v in allowed else None


def _peg_basis_ok(basis, f):
    if not isinstance(basis, dict) or set(basis) != {"growth_raw", "growth_used", "start", "end"}:
        return False
    raw, used = number(basis["growth_raw"]), number(basis["growth_used"])
    ratios = obj(f.get("ratios"))
    pe, peg = number(ratios.get("pe")), number(ratios.get("peg"))
    return (pe is not None and pe > 0 and peg is not None and peg > 0
            and raw is not None and raw > 0 and used is not None and used > 0 and used == min(raw, .25)
            and allowlist.iso_day(basis["start"]) and allowlist.iso_day(basis["end"])
            and basis["start"] < basis["end"] == f.get("period_end"))


def _fcf_window_ok(window, f):
    if not isinstance(window, dict) or set(window) != {"latest_basis", "latest_end", "years"}:
        return False
    from shared.sec.facts import matched_year

    end = f.get("period_end")
    years, basis, latest = window["years"], window["latest_basis"], window["latest_end"]
    ratios = obj(f.get("ratios"))
    if not (allowlist.iso_day(end) and isinstance(years, list) and len(years) in (0, 3)
            and all(allowlist.iso_day(y) and y <= end for y in years) and years == sorted(set(years))):
        return False
    if ratios.get("fcf_yield") is not None and len(years) != 3:
        return False
    if ratios.get("fcf_yield_latest") is not None and basis is None:
        return False
    if years and (date.fromisoformat(years[-1]).year <= 2 or
                  not all(matched_year(years[-1], n, [years[2-n]]) for n in (1, 2))):
        return False
    if basis is None:
        return latest is None and not years
    if basis not in ("fy", "ttm") or not allowlist.iso_day(latest) or latest > end:
        return False
    if basis == "fy":
        return not years or latest == years[-1]
    return latest == end and (not years or years[-1] < latest)


def _metadata(price, end, ratios):
    """Project only public fields stored at calculation time. Never infer EPS growth from a rounded PEG."""
    f = {"period_end": end, "ratios": ratios}
    peg = obj(price.get("peg_basis"))
    basis = {k: peg.get(k) for k in ("growth_raw", "growth_used", "start", "end")}
    basis = basis if _peg_basis_ok(basis, f) else None
    reason = price.get("peg_reason")
    # A known reason can only accompany a missing PEG. Old cards have no reason or basis.
    reason = reason if obj(ratios).get("peg") is None and reason in PEG_REASONS else None
    fcf = obj(price.get("fcf_window"))
    window = {k: fcf.get(k) for k in ("latest_basis", "latest_end", "years")}
    window = window if _fcf_window_ok(window, f) else None
    return {"peg_basis": basis, "peg_reason": reason, "fcf_window": window}


def valuation(price, dated):
    """Which session the ratios belong to and why any are missing (schema 6). Cards written before the 2026-12-18 valuation
    rules carry no dates: they stay unknown (None), never guessed."""
    as_of, fx = price.get("valuation_as_of"), price.get("fx_as_of")
    reasons = price.get("reasons")
    return {"as_of": as_of if dated and allowlist.iso_day(as_of) else None,
            "fx_as_of": fx if dated and allowlist.iso_day(fx) else None,
            "reasons": [x for x in reasons if x in REASONS][:6] if isinstance(reasons, list) else []}


def project(data, moat, dated, closed, schema=6):
    source = obj(data.get("source"))
    end = source.get("period_end")
    measures = obj(data.get("measures"))
    metrics = {}
    for key in MEASURES:
        item = obj(measures.get(key))
        if item:
            metrics[key] = {"value": number(item.get("value")), "mark": choice(item.get("mark"), MARKS),
                            "decisive": item.get("decisive") == "yes"}
    # Older cards can contain a rounded -100% or a thousandfold unit jump. Leave history untouched.
    shares = metrics.get("share_count")
    if shares and shares["value"] is not None and not (-.99 < shares["value"] < 99):
        shares.update(value=None, mark=None)
    cash = obj(data.get("free_cash"))
    currency = choice(cash.get("currency"), CURRENCIES)
    price = obj(data.get("price"))
    warnings = data.get("warnings")
    flags = [key for key in FLAGS if any(isinstance(w, dict) and w.get("name") == key and
             w.get("flag_status") != "closed" and str(w.get("code")) not in closed for w in warnings)] if isinstance(warnings, list) else None
    ratios = {k: number(price.get(k)) for k in RATIOS} if dated else None
    v = valuation(price, dated)
    if schema >= 7:
        v.update(_metadata(price, end, ratios))
    return {
        "report": choice(source.get("report"), FORMS),
        "period_end": end if allowlist.iso_day(end) else None,
        "moat": dict(zip(("date", "customer", "kind", "status"), moat)) if moat else None,
        "metrics": metrics,
        "capex_change_3y_points": number(obj(measures.get("capital_intensity")).get("change_3y_points")),
        "cash": {"currency": currency, **{k: number(cash.get(k)) for k in AMOUNTS}} if currency else None,
        "ratios": ratios,
        "warnings": flags,
        **({"valuation": v} if schema >= 6 else {}),
    }


def validate(d, dated, schema=6):
    if d is None:
        return
    check = allowlist._need
    def fields(o, names):
        check(isinstance(o, dict) and set(o) == set(names), "company fields")
    def numeric(v):
        return v is None or number(v) is not None
    fields(d, ("report", "period_end", "moat", "metrics", "capex_change_3y_points", "cash", "ratios", "warnings",
               *(("valuation",) if schema >= 6 else ())))
    if schema >= 6:
        v = d["valuation"]
        fields(v, ("as_of", "fx_as_of", "reasons", *(("peg_basis", "peg_reason", "fcf_window") if schema >= 7 else ())))
        check(all(x is None or allowlist.iso_day(x) for x in (v["as_of"], v["fx_as_of"])), "valuation dates")
        check(isinstance(v["reasons"], list) and len(v["reasons"]) <= 6 and all(x in REASONS for x in v["reasons"])
              and len(set(v["reasons"])) == len(v["reasons"]), "valuation reasons")
        check(v["as_of"] is None or dated, "valuation date without a price")
    check(d["report"] in (None, *FORMS) and (d["period_end"] is None or allowlist.iso_day(d["period_end"])), "filing")
    m = d["moat"]
    if m is not None:
        fields(m, ("date", "customer", "kind", "status"))
        check(allowlist.iso_day(m["date"]) and m["kind"] in MOATS and m["customer"] in CUSTOMERS and m["status"] in EVIDENCE, "moat")
    check(isinstance(d["metrics"], dict) and set(d["metrics"]).issubset(MEASURES), "metrics")
    for item in d["metrics"].values():
        fields(item, ("value", "mark", "decisive"))
        check(numeric(item["value"]) and item["mark"] in (None, *MARKS) and type(item["decisive"]) is bool, "metric")
    check(numeric(d["capex_change_3y_points"]), "capex")
    cash = d["cash"]
    if cash is not None:
        fields(cash, ("currency", *AMOUNTS))
        check(cash["currency"] in CURRENCIES and all(numeric(cash[k]) for k in AMOUNTS), "cash flow")
    if d["ratios"] is not None:
        fields(d["ratios"], RATIOS)
        check(dated and all(numeric(v) for v in d["ratios"].values()), "valuation ratios")
    if schema >= 7:
        v = d["valuation"]
        basis, reason, window = v["peg_basis"], v["peg_reason"], v["fcf_window"]
        check(reason is None or (reason in PEG_REASONS and obj(d["ratios"]).get("peg") is None), "PEG reason")
        check(basis is None or (reason is None and _peg_basis_ok(basis, d)), "PEG basis")
        check(window is None or _fcf_window_ok(window, d), "FCF window")
    flags = d["warnings"]
    check(flags is None or (isinstance(flags, list) and all(x in FLAGS for x in flags) and len(set(flags)) == len(flags)), "warnings")


def matched_period(start, end, basis):
    if basis not in ("ttm", "annual") or not allowlist.iso_day(start) or not allowlist.iso_day(end):
        return False
    return 1086 <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= 1105


def check_review(review, financials):
    check = allowlist._need
    fields = {"stage", "audit", "moat_evidence", "comparison_start", "comparison_basis"}
    check(isinstance(review, dict) and set(review) == fields, "review fields")
    check(review["stage"] in (None, "new", "review"), "thesis stage")
    check(review["audit"] in (None, "skipped", "pass", "partial", "fail", "error"), "company audit")
    f = financials or {}
    evidence = review["moat_evidence"]
    check(evidence is None or (f.get("moat") is not None and evidence in (
        "no_claim", "no_quote", "quote_mismatch", "rejected", "audit_error", "unconfirmed",
        "supported", "figures_missing_support")), "moat evidence")
    start, basis = review["comparison_start"], review["comparison_basis"]
    if f.get("capex_change_3y_points") is None:
        check(start is None and basis is None, "unexpected comparison period")
    else:
        check(matched_period(start, f["period_end"], basis), "comparison period")


def check_comparison(data, financials, schema=6):
    """Schemas 5–7. Reject unexpected keys and types at every level, including edited local YAML."""
    if data is None:
        return
    from agents.analysis.comparison import SERIES, CHANGES, HORIZONS, MISSING_REASONS
    from shared.sec.facts import matched_year

    check = allowlist._need

    def fields(row, keys, numeric):
        optional = {"missing_reasons"} if schema >= 7 and isinstance(row, dict) and "missing_reasons" in row else set()
        check(isinstance(row, dict) and set(row) == set(keys) | set(numeric) | optional, "comparison fields")
        check(all(row[k] is None or number(row[k]) is not None for k in numeric), "comparison value")
        if optional:
            reasons = row["missing_reasons"]
            check(isinstance(reasons, dict) and all(k in numeric and row[k] is None and v in MISSING_REASONS
                                                   for k, v in reasons.items()), "comparison missing reason")

    def period(row):
        fields(row, ("end", "no_dividend"), SERIES)
        check(allowlist.iso_day(row["end"]), "period end")
        check(row["no_dividend"] is None or type(row["no_dividend"]) is bool, "dividend status")
        return row["end"]

    fields(data, ("annual", "ttm", "growth", "debt_state"), ("conversion_3y", "conversion_ttm", "debt_years"))
    annual = data["annual"]
    check(isinstance(annual, list) and 1 <= len(annual) <= 5, "annual count")
    ends = [period(row) for row in annual]
    check(ends == sorted(set(ends)), "annual order")
    end = (financials or {}).get("period_end")
    check(allowlist.iso_day(end), "analysis period")
    if data["ttm"] is None:
        check(end == ends[-1] and data["conversion_ttm"] is None, "annual basis")
    else:
        check(period(data["ttm"]) == end and end > ends[-1], "TTM basis")
    state, years = data["debt_state"], data["debt_years"]
    check(state in (None, "net_cash", "negative_fcf") and
          (years is None or (years >= 0 and state is None)), "debt state")
    if years is not None or data["conversion_3y"] is not None or state == "negative_fcf":
        check(all(matched_year(ends[-1], n, ends) for n in (1, 2)), "three fiscal years")
    rows = data["growth"]
    check(isinstance(rows, list) and len(rows) == len(HORIZONS), "growth count")
    for row, n in zip(rows, HORIZONS):
        has_reason = schema >= 6 and isinstance(row, dict) and "reason" in row
        fields(row, ("start", "years", *(("reason",) if has_reason else ())), CHANGES)
        if has_reason:
            check(row["reason"] == "perimeter_change" and all(row[k] is None for k in CHANGES if k != "shares"), "growth reason")
        check(type(row["years"]) is int and row["years"] == n, "growth horizon")
        start = row["start"]
        if start is None:
            check(all(row[k] is None for k in CHANGES), "growth without base")
        else:
            check(allowlist.iso_day(start) and date.fromisoformat(end).year > n
                  and matched_year(end, n, [start]), "growth period")
