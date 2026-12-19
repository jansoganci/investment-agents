"""Regression tests for the four fixes after the Phase 2.1 verification (2026-12-19): F-01 … F-04.

Numbers are worked out by hand in each test (price × count), never by calling the code under test.
"""
import types
from datetime import datetime, timezone

import pytest

from agents.analysis import run, valuation
from shared import clock, db as dbmod, prices
from shared.prices import corrections, yahoo
from shared.sec.facts import Facts
from tests.analysis.test_comparison import filings
from tests.test_prices import chart
from tests.test_yahoo_phase2 import QuoteSource, TODAY, effective, put, today, with_shares  # noqa: F401

DAY = "2026-12-17"      # the valuation day (price date)


def counts(*rows):
    """Facts whose cover page carries these (period end, filed, value) counts."""
    raw = filings()
    raw["facts"]["dei"] = {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        {"end": end, "val": val, "form": "10-Q", "accn": f"a-{i}", "filed": filed} for i, (end, filed, val) in enumerate(rows)]}}}
    return Facts(raw, quarters=True)


def value(db, facts, quote=None, price=25.0, day=DAY):
    if not db.execute("SELECT 1 FROM prices WHERE symbol='XYZ' AND date=?", (day,)).fetchone():
        put(db, "XYZ", day, price)
    return valuation.market_value(db, "XYZ", facts, (day, price), quote, TODAY)


# ---- F-01 · the correction command --------------------------------------------------------------------------------------

def snapshot(db):
    return (db.execute("SELECT count(*) FROM prices").fetchone()[0],
            db.execute("SELECT count(*) FROM price_corrections").fetchone()[0], dbmod.version(db))


@pytest.fixture
def cli(db, monkeypatch, capsys):
    """Runs the real `corrections.main` against the test database with a saved Yahoo answer; midday in New York."""
    monkeypatch.setattr(clock, "now_utc", lambda: datetime(2026, 10, 2, 16, 0, tzinfo=timezone.utc))
    put(db, "KO", "2026-10-01", 60.0)
    put(db, "KO", "2026-10-02", 60.0)        # the session that is still open: stored earlier by something else

    def go(*argv, raw=None):
        raw = raw or chart(["2026-09-30", "2026-10-01", "2026-10-02"], [59.0, 62.0, 70.0])   # 10-01 revised, 10-02 open bar
        monkeypatch.setattr(yahoo, "chart", lambda symbol, rng, interval: raw)
        code = corrections.main(["--symbol", "KO", *argv])
        return code, capsys.readouterr()
    return go


def test_the_real_command_runs_and_dry_changes_nothing(db, cli):
    before = snapshot(db)
    code, out = cli("--dry")
    assert code == 0 and "provider_revision" in out.out and "nothing written" in out.out
    assert snapshot(db) == before


def test_dry_refuses_an_old_database_instead_of_upgrading_it(db, cli):
    db.execute("PRAGMA user_version = 17")
    db.commit()
    code, out = cli("--dry")
    assert code == 2 and "version 17" in out.err and "does not upgrade" in out.err
    assert dbmod.version(db) == 17                                  # still not upgraded


def test_dry_and_accept_judge_the_same_closed_days(db, cli):
    _, dry = cli("--dry", "--accept")
    assert "1 proposals" in dry.out                                  # 10-01 only
    assert effective(db, "KO", "2026-10-01")[0] == 60.0             # a dry run applied nothing
    _, real = cli("--accept")
    assert "1 proposals" in real.out and effective(db, "KO", "2026-10-01")[0] == 62.0


def test_accept_never_changes_a_stored_session_that_is_still_open(db, cli):
    cli("--accept")
    assert effective(db, "KO", "2026-10-02")[0] == 60.0             # the open bar's 70.0 was not taken
    assert db.execute("SELECT count(*) FROM price_corrections WHERE date = '2026-10-02'").fetchone()[0] == 0
    # and the stored open day is no more corrected by a plain run, nor by reconcile called directly
    cli()
    rows, _, _, _, _ = prices.parse_answer(db, "KO", chart(["2026-10-02"], [70.0]))
    out = corrections.reconcile(db, "KO", rows, {}, {}, accept=True, tz="America/New_York")
    assert out == [] and effective(db, "KO", "2026-10-02")[0] == 60.0


def test_the_same_open_session_is_corrected_once_it_has_closed(db, cli, monkeypatch):
    monkeypatch.setattr(clock, "now_utc", lambda: datetime(2026, 10, 2, 23, 0, tzinfo=timezone.utc))   # 19:00 in New York
    cli("--accept")
    assert effective(db, "KO", "2026-10-02")[0] == 70.0


# ---- F-02 · the share count belongs to the price day or an earlier day -------------------------------------------------

def test_a_count_dated_after_the_price_day_is_not_used_when_an_earlier_one_exists(db):
    f = counts(("2026-12-10", "2026-12-10", 100.0), ("2026-12-18", "2026-12-18", 120.0))
    mv, shares, as_of, reasons = value(db, f)
    assert (mv, shares, as_of, reasons) == (2500.0, 100.0, "2026-12-10", [])        # 25 × 100, not 25 × 120


def test_only_a_later_count_leaves_the_ratios_empty_with_a_reason(db):
    mv, _, _, reasons = value(db, counts(("2026-12-18", "2026-12-18", 120.0)))
    assert mv is None and reasons == ["shares_after_price"]


def test_a_count_filed_late_but_dated_before_the_price_day_is_fine(db):
    mv, _, as_of, reasons = value(db, counts(("2026-12-10", "2026-12-18", 100.0)))
    assert (mv, as_of, reasons) == (2500.0, "2026-12-10", [])


def test_a_yahoo_quote_cannot_bring_back_a_later_count(db):
    quote = {"marketCap": 3000.0, "regularMarketPrice": 25.0, "currency": "USD"}       # implies 120 shares
    mv, _, _, reasons = value(db, counts(("2026-12-10", "2026-12-10", 100.0), ("2026-12-18", "2026-12-18", 120.0)), quote)
    assert mv is None and reasons == ["shares_mismatch"]                               # the old count is still the one checked


def test_no_count_at_all_is_still_no_shares(db):
    assert value(db, counts())[3] == ["no_shares"]


# ---- F-03 · a split between the count's date and the price day --------------------------------------------------------

@pytest.mark.parametrize("ratio", [2.0, 1.5, 0.125])                                    # 2:1, 3:2, 1:8 reverse
def test_a_split_after_the_count_withholds_the_ratios_without_any_yahoo_quote(db, ratio):
    put(db, "XYZ", "2026-12-14", 25.0, split_ratio=ratio)
    mv, _, as_of, reasons = value(db, counts(("2026-12-10", "2026-12-10", 100.0)), quote=None)
    assert mv is None and reasons == ["shares_before_split"] and as_of == "2026-12-10"


def test_a_quote_that_agrees_with_the_old_count_does_not_switch_the_guard_off(db):
    put(db, "XYZ", "2026-12-14", 25.0, split_ratio=2.0)
    stale = {"marketCap": 2500.0, "regularMarketPrice": 25.0, "currency": "USD"}       # Yahoo still on the pre-split count
    assert value(db, counts(("2026-12-10", "2026-12-10", 100.0)), stale)[3] == ["shares_before_split"]
    missing = {"regularMarketPrice": 25.0, "currency": "USD"}                          # no market cap in the answer
    assert value(db, counts(("2026-12-10", "2026-12-10", 100.0)), missing)[3] == ["shares_before_split"]


def test_a_split_before_the_count_date_does_not_matter(db):
    put(db, "XYZ", "2026-12-05", 25.0, split_ratio=2.0)
    mv, shares, _, reasons = value(db, counts(("2026-12-10", "2026-12-10", 200.0)))
    assert (mv, shares, reasons) == (5000.0, 200.0, [])                                # 25 × 200, no multiplication by 2


def test_a_split_after_the_price_day_does_not_matter(db):
    put(db, "XYZ", "2026-12-18", 12.5, split_ratio=2.0)
    assert value(db, counts(("2026-12-10", "2026-12-10", 100.0)))[3] == []


def test_the_count_is_never_multiplied_so_a_restated_count_cannot_be_counted_twice(db):
    put(db, "XYZ", "2026-12-14", 25.0, split_ratio=2.0)
    f = counts(("2026-12-10", "2026-12-18", 200.0))                                    # period before the split, filed after, already restated
    mv, shares, _, reasons = value(db, f)
    assert mv is None and reasons == ["shares_before_split"]                           # withheld: the scale is not proven, never doubled


def test_a_verified_distribution_of_other_shares_is_not_a_split(db):
    put(db, "XYZ", "2026-12-14", 25.0, split_ratio=1.253)                             # a spin-off listed by Yahoo as a "split"
    f = types.SimpleNamespace(outstanding_shares=lambda not_after=None: {"value": 100.0, "as_of": "2026-12-10"},
                              classify_events=lambda events: {d: "distribution" for d, _ in events}, foreign_issuer=False)
    assert value(db, f)[:2] == (2500.0, 100.0)


def test_an_unverified_event_is_withheld_too(db):
    put(db, "XYZ", "2026-12-14", 25.0, split_ratio=1.253)
    assert value(db, counts(("2026-12-10", "2026-12-10", 100.0)))[3] == ["shares_before_split"]   # no counts on both sides yet


def test_the_stored_split_is_read_even_when_yahoo_does_not_answer(db, today):
    put(db, "XYZ", "2026-12-14", 25.0, split_ratio=2.0)
    put(db, "XYZ", DAY, 25.0)
    f = counts(("2026-12-10", "2026-12-10", 100.0))
    market, notes = run._market(db, "XYZ", "USD", QuoteSource(None), f)                # QuoteSource fails MU only; XYZ has no answer
    assert market.market_value is None and "shares_before_split" in market.reasons


# ---- F-04 · a missing currency is not assumed to be dollars ------------------------------------------------------------

def test_a_price_without_a_currency_is_not_taken_as_dollars(db):
    put(db, "XYZ", DAY, 25.0, currency=None)
    mv, _, _, reasons = value(db, counts(("2026-12-10", "2026-12-10", 100.0)))
    assert mv is None and reasons == ["price_currency_unknown"]


def test_a_price_in_dollars_still_works(db):
    put(db, "XYZ", DAY, 25.0, currency="USD")
    assert value(db, counts(("2026-12-10", "2026-12-10", 100.0)))[0] == 2500.0


def test_an_exchange_rate_without_a_currency_is_not_used(db):
    put(db, "DKKUSD=X", DAY, 0.1428, currency=None)
    assert valuation.fx_for(db, "DKK", DAY) == (None, None, "fx_currency_unknown")
    put(db, "SEKUSD=X", DAY, 0.1, currency="USD")
    assert valuation.fx_for(db, "SEK", DAY) == (0.1, DAY, None)


def test_the_new_reason_codes_have_a_plain_sentence():
    for code in ("shares_after_price", "shares_before_split", "price_currency_unknown", "fx_currency_unknown"):
        assert valuation.REASONS[code]
