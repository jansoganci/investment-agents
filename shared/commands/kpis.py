"""Decision Desk's 23 indicators for analyze and card. Only format stored values.
Definitions and numbering: jansoganci/decision-desk, DECISIONS.md.
"""

from __future__ import annotations

import math

from shared import notify
from shared.export.allowlist import iso_day, valid_close

MISSING = "n/a"


def _number(x, unit="%"):
    if type(x) not in (int, float) or not math.isfinite(x):
        return MISSING
    return f"{x:.2%}" if unit == "%" else f"{x:.2f}{unit}"


def summary(data, moat):
    if data.get("out_of_scope"):
        return "Decision Desk · 23 KPIs out of scope."
    c = data.get("comparison") or {}
    years = c.get("annual") or []
    ttm = c.get("ttm")
    if not years and not ttm:
        return "Decision Desk · No comparison series saved. Grading measures are separate."

    latest = ttm or years[-1]
    period = "Last 12 months" if ttm else "Fiscal year"
    growth = {r["years"]: r for r in c.get("growth", [])}

    def changes(key):
        return " / ".join(_number(growth.get(n, {}).get(key)) for n in (1, 3, 5))

    def value(key, unit="%"):
        return _number(latest.get(key), unit)

    debt = {"net_cash": "net cash", "negative_fcf": "negative FCF"}.get(
        c.get("debt_state"), _number(c.get("debt_years"), " years"))
    dividend = "no dividend" if latest.get("no_dividend") is True else value("dividend_payout")
    advantage = MISSING
    if moat:
        day, kind, status, evidence = moat
        label = "not identified" if kind == "none" else kind.replace("_", " ")
        advantage = f"{label} · {(evidence or status).replace('_', ' ')} · {day}"

    p = data.get("price") or {}
    if not iso_day(p.get("as_of")) or not valid_close(p.get("price")):
        p = {}

    conversion = _number(c.get("conversion_ttm")) if ttm else MISSING
    return "\n".join([
        f"Decision Desk · 23 KPIs · {period} ending {latest['end']}",
        "n/a = unavailable · stored results, not an independent audit",
        "Growth · 1y change / 3y CAGR / 5y CAGR",
        f"1 Revenue {changes('revenue')}",
        f"2 Gross profit {changes('gross')}",
        f"3 EPS {changes('eps')}",
        f"4 Adjusted FCF/share {changes('fcf_per_share')}",
        f"Margins · 5 Gross {value('gross_margin')} · 6 Operating {value('operating_margin')} · 7 Net {value('net_margin')}",
        f"8 Cash conversion · 3 fiscal years {_number(c.get('conversion_3y'))} · last 12 months {conversion}",
        f"9 Adjusted FCF margin {value('fcf_margin')} · 10 CapEx/operating cash {value('capex_ocf')}",
        f"11 Net debt/3-year average adjusted FCF · {debt}",
        f"12 Interest cover {value('interest_cover', 'x')} · 13 Current ratio {value('current_ratio', 'x')}",
        f"14 After-tax return on capital {value('capital_return')} · 15 Return on tangible capital {value('capital_return_tangible')}",
        f"16 Share count change (total, 1 / 3 / 5 years) {changes('shares')}",
        f"17 Dividends/adjusted FCF {dividend} · 18 Stock compensation/revenue {value('stock_comp_revenue')}",
        f"19 Moat · {advantage}",
        f"Price date {p.get('as_of') or MISSING} · 20 P/E {_number(p.get('pe'), 'x')} · 21 PEG {_number(p.get('peg'), '')}",
        f"Adjusted FCF yield · 22 Latest {_number(p.get('fcf_yield_latest'))} · 23 Average {_number(p.get('fcf_yield'))}",
    ])


def with_summary(text, conn, stock_id, data, ticker):
    # Later thesis checks usually have no new moat. Use the dated assessment as Decision Desk does.
    moat = conn.execute(
        "SELECT date, moat_kind, moat_status, moat_reason FROM card_entries "
        "WHERE stock_id=? AND record='fundamental' AND moat_status IS NOT NULL "
        "AND moat_customer IS NOT NULL AND moat_kind IS NOT NULL ORDER BY id DESC LIMIT 1", (stock_id,)
    ).fetchone()
    block = summary(data, moat)
    # Leave room for the command confirmation. Never displace a warning or a sell question.
    if len(text) + len(block) + 2 > notify.MAX_LEN - 100:
        block = f"Decision Desk · 23 KPI details via card {ticker}"
    return f"{text}\n\n{block}"
