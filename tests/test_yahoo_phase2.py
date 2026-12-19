"""Permanent regression tests for the Yahoo data-quality audit (2026-12-18, findings F-01 … F-08).

Reference numbers are computed here from the audit's captured inputs, not by calling the production functions
(MU P/E 7.69 is an audit reference: the test builds the same ratio from a price, a share count and a profit).
"""
import types
from datetime import datetime, timezone

import pytest

from agents.analysis import run, valuation
from agents.analysis.comparison import valuation_fcf
from agents.analysis.measures import Market, analyse
from shared import clock, prices
from shared.prices import corrections, validate, yahoo
from shared.sec.facts import Facts
from shared.sec.synonyms import SYNONYMS
from tests.analysis.test_comparison import filings
from tests.fixtures.loader import sec_facts, sec_submissions
from tests.test_prices import AFTER_CLOSE, FakeSource, chart

TODAY = "2026-12-18"


@pytest.fixture
def today(monkeypatch):
    monkeypatch.setattr(clock, "today_local", lambda now=None: TODAY)


def put(db, symbol, day, close, currency="USD", **extra):
    db.execute("INSERT INTO prices (symbol, date, close, adj_close, currency, source, dividend, split_ratio, created_at) "
               "VALUES (?,?,?,?,?, 'test', ?, ?, '2026-12-18')",
               (symbol, day, close, close, currency, extra.get("dividend"), extra.get("split_ratio")))
    db.commit()


def with_shares(raw, value, end="2026-12-10", filed="2026-12-18", form="10-Q"):
    raw["facts"]["dei"] = {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        {"end": end, "val": value, "form": form, "accn": "a-1", "filed": filed}]}}}
    return raw


# ---- F-08 · input validation -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("close", [0, -5.0, float("inf")])
def test_an_unusable_close_is_not_stored_and_is_reported(db, close):
    report = []
    n = prices.store(db, "KO", chart(["2026-10-01"], [close]), now=AFTER_CLOSE, report=report)
    assert n == 0 and prices.latest_close(db, "KO") is None
    assert report and "close" in report[0]


def test_a_weekend_bar_is_refused_for_a_stock_but_not_for_crypto():
    parsed = {"rows": [("2026-10-03", 10.0, 10.0)], "dividends": [], "splits": [], "currency": "USD"}  # a Saturday
    assert validate.clean("SPY", parsed)[0] == {}
    assert "2026-10-03" in validate.clean("BTC-USD", parsed)[0]


def test_bad_events_are_dropped_with_a_reason():
    parsed = {"rows": [], "dividends": [("2026-10-01", -1.0)], "splits": [("2026-10-01", 0.0), ("2026-10-01", None)],
              "currency": "USD"}
    rows, divs, splits, rejects = validate.clean("KO", parsed)
    assert not divs and not splits and len(rejects) == 3


def test_a_tenfold_jump_without_a_split_is_refused_but_a_split_day_passes():
    base = {"rows": [("2026-10-01", 100.0, 100.0), ("2026-10-02", 1500.0, 1500.0)], "dividends": [], "currency": "USD"}
    assert list(validate.clean("KO", {**base, "splits": []})[0]) == ["2026-10-01"]
    assert len(validate.clean("KO", {**base, "splits": [("2026-10-02", 10.0)]})[0]) == 2


def test_a_currency_pair_that_moves_by_half_in_a_day_is_refused():
    parsed = {"rows": [("2026-10-01", 0.14, 0.14), ("2026-10-02", 0.21, 0.21)], "dividends": [], "splits": [], "currency": "USD"}
    rows, *_ , rejects = validate.clean("DKKUSD=X", parsed)
    assert list(rows) == ["2026-10-01"] and rejects


def test_a_changed_currency_refuses_the_whole_answer():
    parsed = {"rows": [("2026-10-01", 10.0, 10.0)], "dividends": [], "splits": [], "currency": "EUR"}
    rows, *_ , rejects = validate.clean("KO", parsed, known_currency="USD")
    assert rows == {} and "currency changed" in rejects[0]


def test_one_symbol_failing_with_any_error_does_not_stop_the_job(db):
    class Bad(FakeSource):
        def chart(self, symbol, range_, interval):
            if symbol == "SPY":
                raise ValueError("unexpected shape")
            return super().chart(symbol, range_, interval)

    msg = prices.run_job(db, Bad())
    assert "SPY" in msg and "unexpected" in msg
    assert prices.latest_close(db, "GC=F") is not None  # a later symbol was still stored


def test_a_24_hour_bar_is_not_stored_before_the_calendar_day_is_over(db):
    raw = chart(["2026-10-02"], [41.2], symbol="TRY=X")
    raw["meta"]["exchangeTimezoneName"] = "Europe/London"
    assert prices.store(db, "TRY=X", raw, now=datetime(2026, 10, 2, 20, 0, tzinfo=timezone.utc)) == 0   # 21:00 in London
    assert prices.store(db, "TRY=X", raw, now=datetime(2026, 10, 3, 1, 0, tzinfo=timezone.utc)) == 1


# ---- F-03 · corrections ------------------------------------------------------------------------------------------------

DAY1 = datetime(2026, 10, 5, 23, 0, tzinfo=timezone.utc)
DAY2 = datetime(2026, 10, 6, 23, 0, tzinfo=timezone.utc)
DAY3 = datetime(2026, 10, 7, 23, 0, tzinfo=timezone.utc)


def effective(db, symbol="KO", day="2026-10-01"):
    return db.execute("SELECT close, dividend, split_ratio FROM prices_effective WHERE symbol=? AND date=?",
                      (symbol, day)).fetchone()


def test_prices_stays_append_only_and_so_do_corrections(db):
    put(db, "KO", "2026-10-01", 60.0)
    with pytest.raises(Exception, match="never overwritten"):
        db.execute("UPDATE prices SET close = 1")
    corrections._write(db, "KO", "2026-10-01", "close", 61.0, "applied", "x", 60.0, "yahoo", "", None)
    with pytest.raises(Exception, match="never"):
        db.execute("DELETE FROM price_corrections")
    assert effective(db)[0] == 61.0 and db.execute("SELECT close FROM prices").fetchone()[0] == 60.0


def test_late_arriving_values_fill_an_event_row_once(db):
    put(db, "KO", "2026-10-01", None)
    raw = chart(["2026-10-01"], [60.0], dividends=[("2026-10-01", 0.5)])
    prices.store(db, "KO", raw, now=AFTER_CLOSE)
    assert effective(db) == (60.0, 0.5, None)
    before = db.execute("SELECT count(*) FROM price_corrections").fetchone()[0]
    prices.store(db, "KO", raw, now=AFTER_CLOSE)   # the same answer again: nothing new
    assert db.execute("SELECT count(*) FROM price_corrections").fetchone()[0] == before >= 2


def test_a_revision_waits_for_a_second_day_then_applies_once(db):
    prices.store(db, "KO", chart(["2026-10-01"], [60.0]), now=AFTER_CLOSE)
    revised = chart(["2026-10-01"], [60.6])      # 1 % different
    prices.store(db, "KO", revised, now=DAY1)
    assert effective(db)[0] == 60.0                          # seen once: only recorded as pending
    prices.store(db, "KO", revised, now=DAY1)                # the same day again: still one pending row
    assert db.execute("SELECT count(*) FROM price_corrections WHERE status='pending'").fetchone()[0] == 1
    prices.store(db, "KO", revised, now=DAY2)                # a later day shows the same value: confirmed
    assert effective(db)[0] == 60.6
    n = db.execute("SELECT count(*) FROM price_corrections").fetchone()[0]
    prices.store(db, "KO", revised, now=datetime(2026, 10, 7, 23, 0, tzinfo=timezone.utc))
    assert db.execute("SELECT count(*) FROM price_corrections").fetchone()[0] == n   # repeated runs add nothing
    assert db.execute("SELECT close FROM prices").fetchone()[0] == 60.0              # the base row is untouched


def test_a_difference_inside_the_tolerance_is_not_a_correction(db):
    prices.store(db, "KO", chart(["2026-10-01"], [60.0]), now=AFTER_CLOSE)
    prices.store(db, "KO", chart(["2026-10-01"], [60.005]), now=DAY1)
    assert db.execute("SELECT count(*) FROM price_corrections").fetchone()[0] == 0


def test_a_large_difference_is_never_applied_by_itself(db):
    prices.store(db, "KO", chart(["2026-10-01"], [60.0]), now=AFTER_CLOSE)
    for now in (DAY1, DAY2):
        prices.store(db, "KO", chart(["2026-10-01"], [30.0]), now=now)
    assert effective(db)[0] == 60.0
    props = corrections.reconcile(db, "KO", {"2026-10-01": (30.0, 30.0)}, {}, {}, DAY3, dry=True)
    assert props[0]["action"] == "review (large)" and props[0]["reason"] == "provider_revision"
    corrections.reconcile(db, "KO", {"2026-10-01": (30.0, 30.0)}, {}, {}, DAY2, accept=True)  # my decision
    assert effective(db)[0] == 30.0


def test_a_date_that_slipped_by_one_day_is_labelled_and_corrected(db):
    put(db, "TRY=X", "2026-09-29", 41.0, currency="TRY")   # stored one day early: holds the 30th's rate
    put(db, "TRY=X", "2026-09-30", 41.5, currency="TRY")   # and the 30th holds the 1st's
    truth = {"2026-09-29": (40.6, 40.6), "2026-09-30": (41.0, 41.0), "2026-10-01": (41.5, 41.5)}
    props = corrections.reconcile(db, "TRY=X", truth, {}, {}, DAY1, dry=True)
    assert {p["reason"] for p in props} == {"wrong_date"}
    corrections.reconcile(db, "TRY=X", truth, {}, {}, DAY1)
    corrections.reconcile(db, "TRY=X", truth, {}, {}, DAY2)
    assert [effective(db, "TRY=X", d)[0] for d in ("2026-09-29", "2026-09-30")] == [40.6, 41.0]


def test_a_stored_weekend_bar_is_removed_from_the_effective_view(db):
    put(db, "SPY", "2026-10-09", 500.0)    # Friday
    put(db, "SPY", "2026-10-11", 501.0)    # a Sunday: a copy of Monday's close
    put(db, "SPY", "2026-10-12", 501.0)    # Monday
    corrections.reconcile(db, "SPY", {}, {}, {}, datetime(2026, 10, 13, 23, 0, tzinfo=timezone.utc))
    assert prices.latest_close(db, "SPY") == ("2026-10-12", 501.0)
    assert effective(db, "SPY", "2026-10-11") is None and effective(db, "SPY", "2026-10-09")[0] == 500.0
    assert db.execute("SELECT count(*) FROM prices WHERE symbol='SPY'").fetchone()[0] == 3
    corrections.reconcile(db, "SPY", {}, {}, {}, DAY2)   # idempotent
    assert db.execute("SELECT count(*) FROM price_corrections").fetchone()[0] == 1


def test_a_split_ratio_that_changes_waits_for_me(db):
    put(db, "KO", "2026-10-01", 60.0, split_ratio=2.0)
    props = corrections.reconcile(db, "KO", {}, {}, {"2026-10-01": 3.0}, DAY1)
    assert props[0]["action"].startswith("review") and effective(db)[2] == 2.0


# ---- F-04 · corporate-action classes -----------------------------------------------------------------------------------

def test_a_recognised_distribution_stops_looking_like_a_split(db):
    put(db, "GE", "2024-04-02", 160.0, split_ratio=1.253)
    put(db, "GE", "2021-08-02", 100.0, split_ratio=0.125)
    assert prices.splits(db, "GE") == [("2021-08-02", 0.125), ("2024-04-02", 1.253)]
    f = Facts(sec_facts("GE"), sec_submissions("GE"))
    classes = f.classify_events(prices.splits(db, "GE", with_distributions=True))
    assert corrections.record_classes(db, "GE", classes) == 2
    assert corrections.record_classes(db, "GE", classes) == 0          # idempotent
    assert prices.splits(db, "GE") == [("2021-08-02", 0.125)]
    assert prices.splits(db, "GE", with_distributions=True)[-1] == ("2024-04-02", 1.253)   # the history keeps Yahoo's event


def test_the_portfolio_never_multiplies_a_position_by_an_unjudged_spin_off(db):
    from agents.portfolio import marketdata

    put(db, "GE", "2024-04-02", 160.0, split_ratio=1.253)
    put(db, "NVO", "2023-09-20", 40.0, split_ratio=2.0)
    assert marketdata.Series(db, "GE").splits == []
    assert marketdata.Series(db, "NVO").splits == [("2023-09-20", 2.0)]
    corrections.record_classes(db, "NVO", {"2023-09-20": "distribution"})
    assert marketdata.Series(db, "NVO").splits == []


# ---- F-01 / F-09 · one valuation day, the market value from the close and the filed share count -------------------------

def mu_facts(shares=1_130_655_076):
    return Facts(with_shares(filings(), shares), quarters=True)


class QuoteSource(FakeSource):
    def __init__(self, quote):
        super().__init__(fail={"MU", "DKKUSD=X"})
        self.q = quote

    def quote(self, symbol):
        return self.q


def test_mu_valuation_uses_one_session_and_the_filed_share_count(db, today):
    put(db, "MU", "2026-12-16", 790.0)
    put(db, "MU", "2026-12-17", 837.5)                   # the latest completed session
    live = {"marketCap": 915_176_976_432.0, "regularMarketPrice": 806.37, "currency": "USD"}   # Dec 18, intraday, undated
    market, _ = run._market(db, "MU", "USD", QuoteSource(live), mu_facts())
    shares = 1_130_655_076
    assert (market.valuation_as_of, market.fx_as_of, market.reasons) == ("2026-12-17", "2026-12-17", [])
    assert market.market_value == pytest.approx(837.5 * shares) != live["marketCap"]
    result = analyse(mu_facts(), "MU", market)
    ttm_net = 20.0        # the synthetic profit: 20 a year in every period (independent of the code under test)
    assert result.price["pe"] == pytest.approx(837.5 * shares / ttm_net)
    assert result.price["valuation_as_of"] == "2026-12-17"


def test_a_yahoo_share_count_far_from_the_filing_leaves_the_ratios_empty(db, today):
    put(db, "MU", "2026-12-17", 837.5)
    live = {"marketCap": 1.4e12, "regularMarketPrice": 806.37, "currency": "USD"}   # 1.74 bn implied shares
    market, _ = run._market(db, "MU", "USD", QuoteSource(live), mu_facts())
    assert market.market_value is None and market.reasons == ["shares_mismatch"] and market.price == 837.5
    result = analyse(mu_facts(), "MU", market)
    assert result.price["pe"] is None and result.price["fcf_yield"] is None and result.price["reasons"][0] == "shares_mismatch"


def test_no_filed_share_count_means_no_market_value_not_yahoos_undated_one(db, today):
    put(db, "MU", "2026-12-17", 837.5)
    live = {"marketCap": 915e9, "regularMarketPrice": 806.37, "currency": "USD"}
    market, _ = run._market(db, "MU", "USD", QuoteSource(live), Facts(filings()))
    assert market.market_value is None and market.reasons == ["no_shares"]


def test_an_old_stored_price_is_not_a_current_valuation(db, today):
    put(db, "MU", "2026-12-01", 800.0)
    market, _ = run._market(db, "MU", "USD", QuoteSource(None), mu_facts())
    assert market.market_value is None and market.reasons == ["stale_price"] and market.price == 800.0


def test_classes_are_added_and_the_adr_ratio_is_required_for_a_foreign_filer(db, today, monkeypatch):
    raw = with_shares(filings(), 600_000_000)
    raw["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"].append(
        {"end": "2026-12-10", "val": 400_000_000, "form": "10-Q", "accn": "a-1", "filed": "2026-12-18"})
    f = Facts(raw)
    assert f.outstanding_shares()["value"] == 1_000_000_000 and f.outstanding_shares()["classes"] == 2
    put(db, "NVO", "2026-12-17", 40.0)
    foreign = types.SimpleNamespace(outstanding_shares=lambda not_after=None: {"value": 4.444e9, "as_of": "2026-12-17"},
                                    classify_events=lambda events: {}, foreign_issuer=True)
    quote = {"marketCap": 169.56e9, "regularMarketPrice": 38.51, "currency": "USD"}
    last = ("2026-12-17", 40.0)
    assert valuation.market_value(db, "NVO", foreign, last, quote, TODAY)[3] == []             # settings: NVO 1:1
    monkeypatch.setattr(valuation.config, "settings", lambda: {"adr_ratios": {}})
    assert valuation.market_value(db, "NVO", foreign, last, quote, TODAY)[3] == ["adr_ratio_unverified"]
    monkeypatch.setattr(valuation.config, "settings", lambda: {"adr_ratios": {"NVO": 2}})
    assert valuation.market_value(db, "NVO", foreign, last, quote, TODAY)[3] == ["shares_mismatch"]   # a wrong ratio is caught


# ---- F-02 · exchange rate ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rows,day,expect", [
    ([("2026-12-17", 0.142775), ("2026-12-18", 0.142696)], "2026-12-17", (0.142775, "2026-12-17", None)),   # not the later day
    ([("2026-12-14", 0.14)], "2026-12-17", (0.14, "2026-12-14", None)),                                      # 3 days old: allowed
    ([("2026-12-12", 0.14)], "2026-12-17", (None, "2026-12-12", "fx_stale")),                                # 5 days old
    ([("2026-12-18", 0.14)], "2026-12-17", (None, None, "no_fx")),                                           # only a future one
    ([("2026-12-17", -0.14)], "2026-12-17", (None, None, "fx_invalid")),
    ([("2026-12-17", float("inf"))], "2026-12-17", (None, None, "fx_invalid")),
])
def test_fx_is_the_latest_valid_rate_on_or_before_the_valuation_day(db, rows, day, expect):
    for d, close in rows:
        put(db, "DKKUSD=X", d, close, currency="USD")
    assert valuation.fx_for(db, "DKK", day) == expect


def test_a_rate_quoted_the_wrong_way_round_is_refused(db):
    put(db, "DKKUSD=X", "2026-12-17", 7.0, currency="DKK")
    assert valuation.fx_for(db, "DKK", "2026-12-17")[2] == "fx_direction"
    assert valuation.fx_for(db, "USD", "2026-12-17") == (1.0, "2026-12-17", None)


# ---- F-05 / F-06 · adjusted free cash flow windows ----------------------------------------------------------------------

def fcf_raw(by_year, ttm=None):
    """Annual figures per fiscal year-end `end → (op_cash, capex, stock_comp)`; every other figure is the same synthetic one."""
    raw = filings()
    tags = raw["facts"]["us-gaap"]
    for name, i in (("op_cash", 0), ("capex", 1), ("stock_comp", 2)):
        for row in tags[SYNONYMS["us-gaap"][name][0]]["units"]["USD"]:
            if row["form"] == "10-K" and row["end"] in by_year:
                row["val"] = by_year[row["end"]][i]
    return raw


MU_LIKE = {"2023-12-31": (-6000, 700, 13), "2024-12-31": (1000, 1700, 12), "2025-12-31": (60000, 2300, 70)}


def test_the_three_year_average_uses_three_consecutive_completed_years_and_keeps_negatives():
    out = valuation_fcf(Facts(fcf_raw(MU_LIKE)))
    expected = ((-6000 - 700 - 13) + (1000 - 1700 - 12) + (60000 - 2300 - 70)) / 3     # computed here, by hand
    assert out["average_3y"] == pytest.approx(expected) and out["years"] == ["2023-12-31", "2024-12-31", "2025-12-31"]


def test_a_missing_year_makes_the_average_unavailable_never_a_two_year_mean():
    raw = fcf_raw(MU_LIKE)
    tags = raw["facts"]["us-gaap"]
    tags[SYNONYMS["us-gaap"]["capex"][0]]["units"]["USD"] = [
        r for r in tags[SYNONYMS["us-gaap"]["capex"][0]]["units"]["USD"] if r["end"] != "2023-12-31"]
    out = valuation_fcf(Facts(raw))
    assert out["average_3y"] is None and "fcf_window_incomplete" in out["reasons"] and out["latest"] is not None


def test_the_latest_yield_input_is_the_ttm_and_falls_back_to_the_last_fiscal_year():
    ok = valuation_fcf(Facts(fcf_raw(MU_LIKE)))
    assert (ok["latest_basis"], ok["latest_end"]) == ("ttm", "2026-06-30") and ok["latest"] == 57630   # FY2025 + this half − last half
    raw = fcf_raw(MU_LIKE)
    tags = raw["facts"]["us-gaap"]
    key = SYNONYMS["us-gaap"]["capex"][0]
    tags[key]["units"]["USD"] = [r for r in tags[key]["units"]["USD"] if r["end"] != "2026-06-30"]
    fallback = valuation_fcf(Facts(raw))
    assert fallback["latest_basis"] == "fy" and fallback["latest_end"] == "2025-12-31"
    assert fallback["latest"] == pytest.approx(60000 - 2300 - 70) and "fcf_ttm_incomplete" in fallback["reasons"]


def test_ge_average_is_three_fiscal_years_not_two():
    out = valuation_fcf(Facts(sec_facts("GE"), sec_submissions("GE")))
    # the audit's independent figures, from the 10-Ks: 2023 4,135 · 2024 3,392 · 2025 6,939 (million USD)
    assert out["average_3y"] == pytest.approx((4135 + 3392 + 6939) / 3 * 1e6)
    assert out["years"] == ["2023-12-31", "2024-12-31", "2025-12-31"]
    assert out["latest"] == pytest.approx(6939e6) and out["latest_basis"] == "fy"


def test_the_quality_measures_keep_their_own_average():
    raw = fcf_raw(MU_LIKE)
    for row in raw["facts"]["us-gaap"][SYNONYMS["us-gaap"]["op_cash"][0]]["units"]["USD"]:
        if row["end"] == "2026-06-30":
            row["val"] = 100                           # the last 4 quarters now differ from fiscal 2025
    f = Facts(raw)
    r = analyse(f, "MU", Market(market_value=1e6))
    assert r.free_cash["average_3y"] == pytest.approx((-6713 - 712 + 57710) / 3)  # unchanged: 2023, 2024, TTM (57630 + 95 − 15)
    assert r.price["fcf_yield"] * 1e6 == pytest.approx((-6713 - 712 + 57630) / 3)   # valuation: 2023, 2024, 2025
    assert r.price["fcf_window"]["years"] == ["2023-12-31", "2024-12-31", "2025-12-31"]


# ---- F-07 · comparability across a change of the company's perimeter ---------------------------------------------------

def _growth_rows(ticker, events):
    from agents.analysis.comparison import comparison
    f = Facts(sec_facts(ticker), sec_submissions(ticker))
    return {g["years"]: g for g in comparison(f, Market(splits=events))["growth"]}


def test_growth_is_withheld_across_a_verified_spin_off_but_shares_are_still_compared():
    rows = _growth_rows("GE", [("2021-08-02", .125), ("2023-01-04", 1.281), ("2024-04-02", 1.253)])
    for years in (3, 5):                                    # both windows contain a spin-off
        g = rows[years]
        assert g["reason"] == "perimeter_change"
        assert all(g[k] is None for k in ("revenue", "gross", "eps", "fcf_per_share"))
        assert g["shares"] is not None
    assert "reason" not in rows[1]                          # the one-year window starts after the last spin-off


def test_a_genuine_split_is_not_a_perimeter_change():
    rows = _growth_rows("NVO", [("2023-09-20", 2.0)])
    assert all("reason" not in g for g in rows.values())


def test_without_any_event_nothing_is_withheld():
    rows = _growth_rows("GE", [])
    assert all("reason" not in g for g in rows.values())
