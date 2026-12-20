"""Compact figures the reading auditor may check a computed claim against.

The values are the ones already calculated for this analysis. This module does not recompute a KPI, and it does not
read the filing. A missing value stays null, with a reason only when the result already records one.
"""

from __future__ import annotations


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _series(r, name, end):
    series = (getattr(r, "series", None) or {}).get(name) or {}
    if end in series:
        return _num(series.get(end))
    item = ((getattr(r, "figures", None) or {}).get(name) or {}).get(end)
    return _num(getattr(item, "value", None))


def _line(name, value, unit, period, end, method, numerator=None, denominator=None, reason=None, basis=None):
    parts = [f"{name}={('null' if value is None else value)}", f"unit={unit}", "scope=consolidated",
             f"period={period}", f"end={end or 'null'}", f"method={method}"]
    if basis:
        parts.append(f"basis={basis}")
    if numerator is not None:
        parts.append(f"numerator={numerator}")
    if denominator is not None:
        parts.append(f"denominator={denominator}")
    if value is None:
        parts.append(f"reason={reason or 'not computed'}")
    elif reason:
        parts.append(f"reason={reason}")
    return " ".join(parts)


def block(r) -> str:
    """One OUR FIGURES block for the reading audit. Empty when there is no result."""
    if r is None:
        return ""
    currency = getattr(r, "currency", None) or "null"
    comparison = getattr(r, "comparison", None) or {}
    latest = comparison.get("ttm") or ((comparison.get("annual") or [None])[-1])
    period = "ttm" if comparison.get("ttm") else "fy"
    end = (latest or {}).get("end") or getattr(r, "last", None)
    lines = [
        "OUR FIGURES",
        "Computed by code from SEC data for this analysis. Not a filing sentence. Not an independent raw-data audit.",
        f"currency={currency} scope=consolidated",
    ]

    def margin(name, method, num_key, den_key="revenue"):
        value = _num((latest or {}).get(name))
        numerator = _series(r, num_key, end) if end else None
        denominator = _series(r, den_key, end) if end else None
        reason = None if value is not None else "not computed"
        lines.append(_line(name, value, "ratio", period, end, method, numerator, denominator, reason))

    margin("gross_margin", "gross_profit/revenue", "gross")
    margin("operating_margin", "operating_income/revenue", "operating")
    margin("net_margin", "net_income/revenue", "net")
    margin("fcf_margin", "adjusted_fcf/revenue", "fcf")
    cover = _num((latest or {}).get("interest_cover"))
    lines.append(_line("interest_cover", cover, "times", period, end, "operating_income/interest_expense",
                       _series(r, "operating", end) if end else None, _series(r, "interest", end) if end else None,
                       None if cover is not None else "not computed"))

    debt = (getattr(r, "debt", None) or {}).get(getattr(r, "last", None))
    debt_value = _num(getattr(debt, "value", None)) if debt is not None else None
    parts = getattr(debt, "parts", None) or {}
    debt_line = _line("debt", debt_value, currency, "balance_sheet", getattr(r, "last", None),
                      "sum of debt parts already stored on the result", reason=None if debt_value is not None else "not computed")
    if parts:
        debt_line += " parts=" + ",".join(f"{k}:{v}" for k, v in parts.items())
    lines.append(debt_line)

    price = getattr(r, "price", None) or {}
    window = price.get("fcf_window") or {}
    reasons = price.get("reasons") or []
    latest_fcf = _num(price.get("fcf_yield_latest"))
    fcf_reason = next((x for x in reasons if str(x).startswith("fcf_")), None)
    lines.append(_line("fcf_yield_latest", latest_fcf, "ratio", window.get("latest_basis") or "null",
                       window.get("latest_end"), "latest adjusted fcf / market value",
                       reason=fcf_reason or (None if latest_fcf is not None else "not computed"),
                       basis=window.get("latest_basis")))
    years = window.get("years") or []
    avg = _num(price.get("fcf_yield"))
    lines.append(_line("fcf_yield_average", avg, "ratio", "fy", years[-1] if years else None,
                       "average of the listed fiscal-year adjusted fcf / market value",
                       reason=None if avg is not None else "not computed",
                       basis=",".join(years) if years else None))

    share = (getattr(r, "measures", None) or {}).get("share_count") or {}
    share_value = _num(share.get("value"))
    lines.append(_line("share_count_measure", share_value, "ratio", "measure_window", getattr(r, "last", None),
                       "grading share-count change; see basis note",
                       reason=None if share_value is not None else (share.get("note") or "not computed"),
                       basis=share.get("note")))

    for row in comparison.get("growth") or []:
        years_n = row.get("years")
        start = row.get("start")
        for key, unit, method in (("revenue", "ratio", "change over the growth window"),
                                  ("eps", "ratio", "change over the growth window"),
                                  ("shares", "ratio", "split-adjusted diluted share change"),
                                  ("fcf_per_share", "ratio", "change over the growth window")):
            value = _num(row.get(key))
            reason = row.get("reason") if value is None and row.get("reason") else (None if value is not None else "not computed")
            lines.append(_line(f"{key}_growth_{years_n}y", value, unit, "growth_window", end, method,
                               reason=reason, basis=f"start={start or 'null'}"))

    debt_years = _num(comparison.get("debt_years"))
    state = comparison.get("debt_state")
    lines.append(_line("debt_years", debt_years, "years", "balance_sheet_and_3fy", end,
                       "net debt / average adjusted fcf of the last three fiscal years",
                       reason=state or (None if debt_years is not None else "not computed"),
                       basis=state))
    return "\n".join(lines)
