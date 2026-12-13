"""A read-only look at the figures the auditor disputed (2026-12-13: KO net profit, IBM and KO debt): for each ticker, every
debt-like and net-profit tag SEC holds for the last two annual ends and the latest end, next to the debt and net profit we use.
Nothing is written; no AI call.

    uv run python -m agents.analysis.figurecheck KO IBM
"""

from __future__ import annotations

import re
import sys

from shared import sec
from shared.sec import FORMS_ANNUAL, FORMS_QUARTER
from shared.sec.facts import Facts

PATTERN = re.compile(r"Debt|Borrowing|Loan|NotesPayable|CommercialPaper|NetIncomeLoss|ProfitLoss", re.I)
SKIP = re.compile(r"Interest|Proceeds|Repayment|Payments|Issued|Fair Value|FairValue|Receivable|Gain|Loss.*Extinguishment|"
                  r"Maturities.*(Year|After)|Instrument(Face|Interest|Term)|Weighted|Percentage|Rate", re.I)


def lines_for(facts: Facts, ticker: str) -> list[str]:
    """Our net profit and debt per end, then every debt-like / net-profit tag SEC holds at those ends (bn)."""
    ends = facts.ends[-3:]
    out = [f"{ticker} · {facts.name} · {facts.taxonomy} · ends {', '.join(ends)}"]
    net, debt = facts.annual("net"), facts.debt()
    for e in ends:
        n, d = net.get(e), debt.get(e)
        out.append(f"  {facts.year_label(e)}: net we use {n.value/1e9:.3f} bn ({n.tag})" if n else
                   f"  {facts.year_label(e)}: net not found")
        if d:
            parts = " + ".join(f"{k} {v/1e9:.3f}" for k, v in d.parts.items())
            out.append(f"    debt we use {d.value/1e9:.3f} bn = {parts}" + (f" · {d.checked}" if d.checked else ""))
        else:
            out.append("    debt not found")
    out.append("  SEC tags (bn):")
    for tag in sorted(facts.raw):
        if not PATTERN.search(tag) or SKIP.search(tag):
            continue
        flow = bool(re.search(r"NetIncomeLoss|ProfitLoss", tag))
        vals = []
        for e in ends:
            forms = FORMS_QUARTER if e == facts.ttm_end else FORMS_ANNUAL
            v = (facts._best(tag, facts.currency, e, forms, duration=(350, 380)) if flow and e != facts.ttm_end
                 else None if flow else facts._best(tag, facts.currency, e, forms))
            if v is not None:
                vals.append(f"{facts.year_label(e)} {v.value/1e9:.3f}")
        if vals:
            out.append(f"    {tag}: " + " · ".join(vals))
    return out


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("usage: python -m agents.analysis.figurecheck TICKER [TICKER …]")
        return 2
    for ticker in argv:
        hit = sec.lookup(ticker.upper())
        if hit is None:
            print(f"{ticker}: not found at SEC")
            continue
        cik = hit["cik"]
        facts = Facts(sec.company_facts(cik), sec.submissions(cik))
        print("\n".join(lines_for(facts, ticker.upper())))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
