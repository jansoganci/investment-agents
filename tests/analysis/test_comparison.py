"""Offline tests. All company data is either synthetic or a saved SEC fixture."""
import pytest

from agents.analysis.comparison import comparison
from agents.analysis.measures import Market, analyse
from shared.sec.facts import Facts
from shared.sec.synonyms import SYNONYMS
from tests.fixtures.loader import sec_facts, sec_submissions


def filings(skip=(), split=False):
    tags = {}
    for y in range(2019, 2027):
        for q in (False, True):
            if not q and y == 2026:
                continue
            end = f"{y}-" + ("06-30" if q else "12-31")
            count = 20 if split and y >= 2024 else 10
            values = dict(revenue=100+y-2020, gross=55, operating=30, pretax=25, tax=5, net=20,
                          op_cash=40, capex=8, stock_comp=2, dividends=6, shares=count,
                          eps=20/count, interest=3, cash=10, assets=160, current_liabilities=50,
                          goodwill=20, current_assets=100)
            for name, value in values.items():
                if (name, end) in skip:
                    continue
                point = name in ("cash", "assets", "current_liabilities", "current_assets", "goodwill")
                tag = "AssetsCurrent" if name == "current_assets" else SYNONYMS["us-gaap"][name][0]
                unit = {"shares": "shares", "eps": "USD/shares"}.get(name, "USD")
                rows = tags.setdefault(tag, {"units": {unit: []}})["units"][unit]
                row = dict(end=end, val=value, form="10-Q" if q else "10-K", accn=end, filed=end)
                if not point:
                    row["start"] = f"{y}-01-01"
                    if q and name != "shares":
                        row["val"] /= 2
                rows.append(row)
    return {"facts": {"us-gaap": tags}}


def test_annual_and_ttm_do_not_displace_each_other():
    f = Facts(filings())
    p = comparison(f, Market())
    assert [r["end"] for r in p["annual"]] == [f"{y}-12-31" for y in range(2021, 2026)]
    assert p["ttm"]["end"] == "2026-06-30"
    assert p["annual"][-1]["gross_margin"] == pytest.approx(55/105)
    assert p["ttm"]["current_ratio"] == 2
    assert p["ttm"]["interest_cover"] == 10
    assert p["ttm"]["capital_return"] == pytest.approx(.24)
    assert p["ttm"]["capital_return_tangible"] == pytest.approx(.3)
    assert p["ttm"]["capex_ocf"] == .2
    assert p["ttm"]["dividend_payout"] == .2
    assert p["conversion_3y"] == p["conversion_ttm"] == 1.5
    assert p["growth"][2]["revenue"] == pytest.approx((105.5/100.5)**.2 - 1)
    assert p["growth"][2]["fcf_per_share"] == 0
    assert f.ends[-2] == "2024-12-31" and not f.misses


def test_missing_is_not_shortened_or_zero():
    f = Facts(filings({("op_cash", "2023-12-31"), ("dividends", "2025-12-31"),
                       ("shares", "2026-06-30"), ("revenue", "2021-06-30")}))
    p = comparison(f, Market())
    assert p["conversion_3y"] is None and p["conversion_ttm"] == 1.5
    assert p["growth"][-1]["revenue"] is None
    assert p["growth"][0]["fcf_per_share"] is None
    assert p["annual"][-1]["no_dividend"] is None


def test_confirmed_split_and_annual_only():
    facts = Facts(filings(split=True), quarters=False)
    p = comparison(facts, Market(splits=[("2024-01-02", 2)]))
    assert p["ttm"] is None and p["conversion_ttm"] is None
    assert p["growth"][1]["shares"] == p["growth"][1]["eps"] == 0
    assert comparison(facts, Market())["growth"][1]["shares"] is None


@pytest.mark.parametrize("ticker", ["KO", "NVDA", "NVO", "RIVN", "PLTR"])
def test_display_is_independent_of_scoring(ticker):
    f = Facts(sec_facts(ticker), sec_submissions(ticker))
    market = Market(splits=[("2021-07-20", 4), ("2024-06-10", 10)] if ticker == "NVDA" else [])
    before = analyse(f, ticker, market)
    misses = list(f.misses)
    p = comparison(f, market)
    assert f.misses == misses
    assert p["annual"][-1]["end"] == f.annual_ends[-1]
    assert bool(p["ttm"]) == bool(f.ttm_end)
    assert analyse(f, ticker, market).measures == before.measures


@pytest.mark.parametrize("debt,ocf,years,state", [(70, 40, 2, None), (5, 40, None, "net_cash"),
                                                  (70, 5, None, "negative_fcf"), (70, 10, None, None)])
def test_debt_and_dividend_boundaries(debt, ocf, years, state):
    raw = filings()
    tags = raw["facts"]["us-gaap"]
    tags["LongTermDebt"] = {"units": {"USD": [
        dict(form="10-Q", end="2026-06-30", filed="2026-08-01", val=debt, accn="latest")]}}
    for key, value in [("op_cash", ocf), ("dividends", 0), ("interest", 0)]:
        for row in tags[SYNONYMS["us-gaap"][key][0]]["units"]["USD"]:
            row["val"] = value if row["form"] == "10-K" else value / 2
    p = comparison(Facts(raw), Market())
    assert (p["debt_years"], p["debt_state"]) == (years, state)
    assert p["ttm"]["no_dividend"] is True
    assert p["ttm"]["interest_cover"] is None
    assert p["ttm"]["dividend_payout"] == (0 if ocf > 10 else None)


def test_no_shortened_horizon_or_substitution_for_missing_year():
    raw = filings()
    for item in raw["facts"]["us-gaap"].values():
        for rows in item["units"].values():
            rows[:] = [r for r in rows if not r["end"].startswith(("2020", "2023"))]
    p = comparison(Facts(raw, quarters=False), Market())
    assert [row["end"][:4] for row in p["annual"]] == ["2021", "2022", "2024", "2025"]
    assert p["growth"][-1]["start"] is None and p["growth"][-1]["eps"] is None
    assert p["conversion_3y"] is None


def test_unmatched_quarter_is_not_a_yearly_share_average():
    raw = filings()
    rows = raw["facts"]["us-gaap"][SYNONYMS["us-gaap"]["shares"][0]]["units"]["shares"]
    rows[-1]["start"] = "2026-04-01"
    p = comparison(Facts(raw), Market())
    for row in p["growth"]:
        assert row["shares"] is None and row["fcf_per_share"] is None
        assert row["revenue"] is not None
