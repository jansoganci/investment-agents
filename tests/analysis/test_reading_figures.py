"""A2: the reading auditor receives computed figures and their periods. No network, no paid AI.

Delivery is not an AI verdict. Fake answers only test the quote gate: a figures line may support a computed claim,
but an invented quote still cannot pass, and a missing figure is not turned into a pass by code.
"""

import gzip
import hashlib
import json
from pathlib import Path

import pytest

from agents.analysis import our_figures
from agents.analysis.comparison import comparison
from agents.analysis.measures import Market, analyse
from shared import auditor
from shared.ai.fake import FakeAI
from shared.sec import filing
from shared.sec.facts import Facts

ARCHIVE = Path.home() / "investment-agents-data" / "source_archive"
FILES = {
    "wmt_10q": ARCHIVE / "d8" / "d864d8c8abf773b2126223d4486c1e221bc2b120af72798daae530e476135533.gz",
    "wmt_facts": ARCHIVE / "05" / "05aff527f9a1343daa31292b3747885b9dc4dade59223c65e2e142698f9fe93b.gz",
    "wmt_subs": ARCHIVE / "0a" / "0ab1f7b07ca1c74f8d1abd6fbe426e6f7c04969063a2fd39d9a785c0e7193b94.gz",
    "mu_10q": ARCHIVE / "c0" / "c01e9c5ff504795d8c42ce29dbbfb49690b937370679ec1d6053fc891178a089.gz",
    "mu_facts": ARCHIVE / "3f" / "3fa636e9b2d1c3bc9f8df30000a7423cd418b7b4d55e0dd3e6d563fda8869680.gz",
    "mu_subs": ARCHIVE / "43" / "438097229e507f4900d45426de0fd52652b010584c20e8834ac452c1a8ee4026.gz",
}
MARKET = {
    "WMT": Market(splits=[("2024-02-26", 3.0)], market_value=964311254512.3391, price=121.78, fx=1.0,
                  as_of="2026-12-18", valuation_as_of="2026-12-18", fx_as_of="2026-12-18"),
    "MU": Market(splits=[], market_value=911726328113.3433, price=806.37, fx=1.0,
                 as_of="2026-12-18", valuation_as_of="2026-12-18", fx_as_of="2026-12-18"),
}

pytestmark = pytest.mark.usefixtures("db")


def _raw(path: Path):
    raw = gzip.decompress(path.read_bytes())
    assert hashlib.sha256(raw).hexdigest() == path.name[:-3]
    return raw


def _result(ticker: str):
    facts = Facts(json.loads(_raw(FILES[f"{ticker.lower()}_facts"])), json.loads(_raw(FILES[f"{ticker.lower()}_subs"])))
    result = analyse(facts, ticker, MARKET[ticker])
    result.comparison = comparison(facts, MARKET[ticker])
    return result


def _text(ticker: str) -> str:
    return filing.html_to_text(_raw(FILES[f"{ticker.lower()}_10q"]).decode("utf-8", errors="replace"))


def _prompt(monkeypatch, items, text, figures):
    fake = FakeAI(lambda *_: [{"id": i["id"], "verdict": "not_found", "quote": "", "reason": "stub"} for i in items]).install(monkeypatch)
    auditor.audit("reading", items, text, figures=figures)
    return fake.calls[0][2]


def _line(block, prefix):
    return next(line for line in block.splitlines() if line.startswith(prefix))


needs_archive = pytest.mark.skipif(not all(p.exists() for p in FILES.values()), reason="local WMT/MU archive is not on this machine")


def test_figures_quote_must_be_copied_from_the_block(monkeypatch):
    figures = "OUR FIGURES\noperating_margin=0.0448 unit=ratio scope=consolidated period=ttm end=2026-10-31 method=operating_income/revenue"
    item = [{"id": "thesis_check", "kind": "thesis_check", "claim": "operating margin is 4.5%", "quote": ""}]
    line = figures.splitlines()[1]
    FakeAI(lambda *_: [{"id": "thesis_check", "verdict": "pass", "quote": line, "reason": "same period"}]).install(monkeypatch)
    assert auditor.audit("reading", item, "The filing does not print this ratio.", figures=figures).items[0]["verdict"] == "pass"
    FakeAI(lambda *_: [{"id": "thesis_check", "verdict": "pass", "quote": "operating_margin=0.0999 unit=ratio scope=consolidated", "reason": "invented"}]).install(monkeypatch)
    bad = auditor.audit("reading", item, "The filing does not print this ratio.", figures=figures)
    assert bad.items[0]["verdict"] == "not_found" and "no verified quote" in bad.items[0]["reason"]
    FakeAI(lambda *_: [{"id": "thesis_check", "verdict": "pass", "quote": "", "reason": "missing"}]).install(monkeypatch)
    empty = auditor.audit("reading", item, "The filing does not print this ratio.", figures=figures)
    assert empty.items[0]["verdict"] == "not_found"


FIGURES = "\n".join([
    "OUR FIGURES",
    "Computed by code from SEC data for this analysis. Not a filing sentence. Not an independent raw-data audit.",
    "operating_margin=0.0448 unit=ratio scope=consolidated period=ttm end=2026-10-31 method=operating_income/revenue",
    "debt=64292000000 unit=USD scope=consolidated period=balance_sheet end=2026-10-31 method=sum of debt parts",
    "fcf_margin=null unit=ratio scope=consolidated period=ttm end=2026-10-31 method=adjusted_fcf/revenue reason=not computed",
])
MARGIN_LINE = FIGURES.splitlines()[2]
DEBT_LINE = FIGURES.splitlines()[3]
NULL_LINE = FIGURES.splitlines()[4]
FILING = "Walmart U.S. comparable sales increased 3.4% and 3.6% for the three and nine months ended October 31, 2026."


def _verdict(monkeypatch, item, quote, text=FILING, figures=FIGURES):
    FakeAI(lambda *_: [{"id": item["id"], "verdict": "pass", "quote": quote, "reason": "cited"}]).install(monkeypatch)
    return auditor.audit("reading", [item], text, figures=figures).items[0]["verdict"]


def test_a_figures_header_is_not_numeric_evidence(monkeypatch):
    item = {"id": "thesis_check", "kind": "thesis_check", "claim": "operating margin is 4.5%", "quote": ""}
    assert _verdict(monkeypatch, item, "OUR FIGURES") == "not_found"
    assert _verdict(monkeypatch, item, FIGURES.splitlines()[1]) == "not_found"


def test_a_null_figures_line_is_not_numeric_evidence(monkeypatch):
    item = {"id": "thesis_reason:3", "kind": "thesis_reason", "claim": "free cash flow margin is positive", "quote": ""}
    assert _verdict(monkeypatch, item, NULL_LINE) == "not_found"


def test_an_unrelated_ratio_is_not_evidence_for_the_claim(monkeypatch):
    item = {"id": "thesis_check", "kind": "thesis_check", "claim": "operating margin is 4.5%", "quote": ""}
    assert _verdict(monkeypatch, item, DEBT_LINE) == "not_found"
    assert _verdict(monkeypatch, item, MARGIN_LINE) == "pass"


def test_a_qualitative_claim_still_needs_a_filing_quote(monkeypatch):
    item = {"id": "U1", "kind": "company_specific", "claim": "comparable sales increased", "quote": ""}
    assert _verdict(monkeypatch, item, MARGIN_LINE) == "not_found"
    assert _verdict(monkeypatch, item, FILING) == "pass"


def test_a_mixed_claim_needs_both_a_filing_quote_and_a_figures_line(monkeypatch):
    item = {"id": "thesis_check", "kind": "thesis_check", "quote": "",
            "claim": "operating margin is 4.5% and Walmart U.S. comparable sales stayed positive"}
    assert _verdict(monkeypatch, item, MARGIN_LINE) == "not_found"
    assert _verdict(monkeypatch, item, FILING) == "not_found"
    assert _verdict(monkeypatch, item, FILING + " | " + MARGIN_LINE) == "pass"
    assert _verdict(monkeypatch, item, FILING + " | " + DEBT_LINE) == "not_found"


def test_an_invented_filing_quote_still_cannot_pass(monkeypatch):
    figures = "OUR FIGURES\noperating_margin=0.0448 unit=ratio scope=consolidated period=ttm end=2026-10-31 method=operating_income/revenue"
    item = [{"id": "U1", "claim": "stores grew", "quote": "", "kind": "company_specific"}]
    FakeAI(lambda *_: [{"id": "U1", "verdict": "pass", "quote": "Walmart opened one hundred new stores this quarter.", "reason": "made up"}]).install(monkeypatch)
    res = auditor.audit("reading", item, "Walmart U.S. comparable sales increased 3.4% and 3.6%.", figures=figures)
    assert res.items[0]["verdict"] == "not_found"


def test_figure_audit_does_not_receive_our_figures(monkeypatch):
    figures = "OUR FIGURES\ndebt=1 unit=USD scope=consolidated period=balance_sheet end=2026-10-31 method=sum"
    fake = FakeAI(lambda *_: [{"id": "debt", "verdict": "not_found", "quote": "", "reason": "stub"}]).install(monkeypatch)
    auditor.audit("figure", [{"id": "debt", "claim": "debt 1", "terms": ["debt"]}], "Long-term debt 1 2", figures=figures)
    assert "OUR FIGURES" not in fake.calls[0][2]


@needs_archive
def test_wmt_figures_keep_share_windows_fcf_period_margin_cover_and_debt(monkeypatch):
    result = _result("WMT")
    block = our_figures.block(result)
    text = _text("WMT")
    items = [{"id": "thesis_reason:3", "kind": "thesis_reason",
              "claim": "Free cash flow covers dividends and share count is down 6.9% over five years."},
             {"id": "thesis_check", "kind": "thesis_check", "quote": "",
              "claim": "operating margin is 4.5%, interest cover is 17.2x, and total debt remains below $70 billion"}]
    prompt = _prompt(monkeypatch, items, text, block)
    assert "FILING MD&A:" in prompt and "OUR FIGURES" in prompt
    assert "increased 28 and 44 basis points" in prompt
    share = _line(block, "share_count_measure=")
    growth = _line(block, "shares_growth_5y=")
    assert "share_count_measure=" in prompt and "shares_growth_5y=" in prompt
    assert share != growth  # the grading window and the comparison window stay separate lines
    fcf = _line(block, "fcf_yield_latest=")
    assert "basis=fy" in fcf and "end=2026-01-31" in fcf and "fcf_ttm_incomplete" in fcf
    margin = _line(block, "operating_margin=")
    assert "period=ttm" in margin and "end=2026-10-31" in margin and "scope=consolidated" in margin
    assert "interest_cover=" in block and "period=ttm" in _line(block, "interest_cover=")
    debt = _line(block, "debt=")
    assert "debt=64292000000" in debt and "end=" in debt and "FinanceLease" in debt
    assert "companyfacts" not in block.lower()


@needs_archive
def test_mu_missing_growth_stays_null_and_periods_are_not_mixed(monkeypatch):
    result = _result("MU")
    block = our_figures.block(result)
    prompt = _prompt(monkeypatch, [{"id": "thesis_reason:1", "kind": "thesis_reason",
                                    "claim": "operating margin at cyclical highs"}], _text("MU"), block)
    assert "OUR FIGURES" in prompt and "FILING MD&A:" in prompt
    eps = _line(block, "eps_growth_3y=")
    assert "eps_growth_3y=null" in eps and "reason=" in eps
    fcf = _line(block, "fcf_yield_latest=")
    assert "basis=ttm" in fcf and "end=2026-12-03" in fcf
    margin = _line(block, "operating_margin=")
    assert "period=ttm" in margin and "end=2026-12-03" in margin
    assert "debt_years=null" in _line(block, "debt_years=") and "net_cash" in _line(block, "debt_years=")


@needs_archive
def test_a1_filing_evidence_still_reaches_the_wmt_reading_prompt(monkeypatch):
    block = our_figures.block(_result("WMT"))
    prompt = _prompt(monkeypatch, [{"id": "thesis_reason:2", "kind": "thesis_reason",
                                    "claim": "Gross profit rate improved 44 basis points over nine months."}],
                     _text("WMT"), block)
    assert "our total outstanding long-term debt increased $7.0 billion" in _text("WMT")
    assert "increased 28 and 44 basis points" in prompt
    assert "decreased 110 and 31 basis points" in prompt
    assert "Consolidated Results of Operations" in prompt and "Sam's Club U.S. Segment" in prompt
