"""Offline tests. All company data is either synthetic or a saved SEC fixture."""
import pytest

from agents.analysis.comparison import _history, comparison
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


NVDA_SPLITS = [("2021-07-20", 4), ("2024-06-10", 10)]


def test_nvda_mixed_filings_and_restatements():
    facts = Facts(sec_facts("NVDA"), sec_submissions("NVDA"))
    rows = _history(facts, facts._annual_ends(limit=7), NVDA_SPLITS)
    # USD and shares in millions. Only H1 2022 is still on the old basis.
    old = rows["2023-07-30"]
    assert old["shares"] == pytest.approx(24914e6)
    assert old["eps"] == pytest.approx((4368 + 8232 - 2274) / 24914)
    assert rows["2025-07-27"]["shares"] == pytest.approx(24655e6)
    assert rows["2026-07-26"]["shares"] == pytest.approx(24397.5e6)
    one, three, five = comparison(facts, Market(splits=NVDA_SPLITS))["growth"]
    assert one["shares"] == pytest.approx(24397.5 / 24655 - 1)
    assert one["fcf_per_share"] == pytest.approx((119765 / 24397.5) / (66351 / 24655) - 1)
    latest = 192880 / 24397.5
    assert one["eps"] == pytest.approx(latest / (86597 / 24655) - 1)
    assert three["shares"] == pytest.approx(24397.5 / 24914 - 1)
    assert three["eps"] == pytest.approx((latest / (10326 / 24914))**(1/3) - 1)
    # FY 2021 had 53 weeks. Its shares already reflect the 4:1 split.
    early = (2510 * 371 + 2529 * 182 - 2496 * 182) / 371 * 10
    assert five["shares"] == pytest.approx(24397.5 / early - 1)
    assert five["eps"] == pytest.approx((latest / (7078 / early))**.2 - 1)
    assert three["fcf_per_share"] is five["fcf_per_share"] is None  # incomplete capex


@pytest.mark.parametrize("splits", [None, [], [("2022-01-01", 10)], [("2024-06-10", 2)]])
def test_nvda_unverified_mixed_scale_is_local_to_affected_periods(splits):
    one, three, five = comparison(Facts(sec_facts("NVDA")), Market(splits=splits))["growth"]
    assert one["shares"] == pytest.approx(24397.5 / 24655 - 1)
    assert three["eps"] is three["shares"] is five["eps"] is five["shares"] is None
    assert three["revenue"] is not None


def test_ttm_eps_and_peg_use_share_days_not_sum_of_eps():
    raw = filings()
    tags = raw["facts"]["us-gaap"]
    # Fewer shares in the current half. Adding the three EPS values would give 2.67.
    tags[SYNONYMS["us-gaap"]["shares"][0]]["units"]["shares"][-1]["val"] = 6
    tags["EarningsPerShareDiluted"]["units"]["USD/shares"][-1]["val"] = 10/6
    f = Facts(raw)
    expected = 20 / ((10 * 365 + 6 * 181 - 10 * 181) / 365)
    assert f.annual("eps")[f.ttm_end].value == pytest.approx(expected)
    r = analyse(f, "TEST", Market(market_value=400))
    growth = (expected / 2)**(365.25 / 1277) - 1
    assert r.price["eps_growth_3y"] == pytest.approx(growth)
    assert r.price["peg"] == pytest.approx(20 / (100 * growth))
    assert comparison(f, Market())["growth"][0]["eps"] == pytest.approx(expected / 2 - 1)


@pytest.mark.parametrize("factor", [2, .125])
def test_current_split_and_reverse_split_need_confirmation_even_for_positive_eps(factor):
    raw = filings()
    tags = raw["facts"]["us-gaap"]
    tags[SYNONYMS["us-gaap"]["shares"][0]]["units"]["shares"][-1]["val"] *= factor
    tags["EarningsPerShareDiluted"]["units"]["USD/shares"][-1]["val"] /= factor
    f = Facts(raw)
    # Without confirmation even a positive FY + YTD - prior YTD must not leak.
    assert f.ttm_end not in f.annual("eps")
    unknown = analyse(f, "TEST", Market(market_value=400))
    assert unknown.price["eps_growth_3y"] is unknown.price["peg"] is None
    market = Market(splits=[("2026-04-01", factor)], market_value=400)
    r = analyse(f, "TEST", market)
    assert r.figures["eps"][f.ttm_end].value == pytest.approx(2 / factor)
    assert r.price["eps_growth_3y"] == pytest.approx(0)
    assert r.price["peg"] is None
    for row in comparison(f, market)["growth"]:
        assert row["eps"] == row["shares"] == row["fcf_per_share"] == 0
    assert f.ttm_end not in f.annual("eps")  # no market-dependent cache


@pytest.mark.parametrize("problem", ["different_profit", "conflict", "missing", "wrong_filing"])
def test_unsupported_eps_does_not_erase_a_valid_share_count(problem):
    raw = filings()
    eps = raw["facts"]["us-gaap"]["EarningsPerShareDiluted"]["units"]["USD/shares"]
    if problem == "different_profit":
        eps[-1]["val"] = .75
    elif problem == "conflict":
        eps.append(dict(eps[-1], val=.99))
    elif problem == "missing":
        eps.pop()
    else:
        eps[-1]["accn"] = "different"
    f = Facts(raw)
    market = Market(market_value=400)
    row = comparison(f, market)["growth"][0]
    assert row["shares"] == row["fcf_per_share"] == 0
    assert row["eps"] is None
    assert analyse(f, "TEST", market).price["peg"] is None


def test_units_and_leap_year_are_independent_of_splits():
    raw = filings()
    tags = raw["facts"]["us-gaap"]
    rows = tags[SYNONYMS["us-gaap"]["shares"][0]]["units"]["shares"]
    for x in rows:
        if x["end"] == "2024-06-30":
            x["val"] = .01  # thousands
    f = Facts(raw)
    rows = _history(f, f._annual_ends(limit=7), [])
    for end in ("2024-06-30", "2025-06-30"):
        assert rows[end]["shares"] == 10
        assert rows[end]["eps"] == 2


def test_ge_profit_does_not_reconcile_to_diluted_eps():
    # FY 2025 net / shares = 8704 / 1068 = 8.15 rounded, but the filing reports 8.14.
    f = Facts(sec_facts("GE"), sec_submissions("GE"))
    market = Market(market_value=1e11)
    r = analyse(f, "GE", market)
    assert r.price["peg"] is r.price["eps_growth_3y"] is None
    assert r.price["pe"] is not None
    one = comparison(f, market)["growth"][0]
    assert one["eps"] is None and one["shares"] is not None


def test_conflicting_share_facts_or_unmatched_period_do_not_yield_per_share_growth():
    for change in ({"val": 11}, {"start": "2026-01-02", "filed": "2026-08-01"}):
        raw = filings()
        rows = raw["facts"]["us-gaap"][SYNONYMS["us-gaap"]["shares"][0]]["units"]["shares"]
        rows.append(dict(rows[-1], **change))
        one = comparison(Facts(raw), Market())["growth"][0]
        assert one["eps"] is one["shares"] is one["fcf_per_share"] is None
        assert one["revenue"] is not None
