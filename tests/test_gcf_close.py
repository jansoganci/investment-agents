"""GC=F (COMEX gold) write rule, owner decision 2026-12-19: only a completed New York day, never a weekend or a US market holiday;
other symbols keep their rule. Throwaway databases only."""

from datetime import date, datetime, timezone

import pytest

from shared import prices
from shared.prices import us_holidays
from tests.test_prices import chart


def tr_0300(day):
    """The nightly job: 03:00 Turkey time on `day` = 00:00 UTC = 19:00 (winter) of the day before in New York."""
    y, m, d = map(int, day.split("-"))
    return datetime(y, m, d, 0, 0, 49, tzinfo=timezone.utc)


def gold(days, closes):
    return chart(days, closes, symbol="GC=F")


def stored(db, symbol="GC=F", view="prices"):
    return {d: c for d, c in db.execute(f"SELECT date, close FROM {view} WHERE symbol=? ORDER BY date", (symbol,))}


def test_a_sunday_bar_is_not_written(db):
    report = []
    prices.store(db, "GC=F", gold(["2026-12-11", "2026-12-13"], [3743.7, 3754.5]), now=tr_0300("2026-12-15"), report=report)
    assert stored(db) == {"2026-12-11": 3743.7}
    assert any("2026-12-13" in r and "weekend" in r for r in report)


def test_the_evening_of_the_same_new_york_day_is_never_written(db):
    # Wednesday 03:00 in Turkey = Tuesday 19:00 in New York: Tuesday's session ended at 17:00 but its bar still moves
    prices.store(db, "GC=F", gold(["2026-12-14", "2026-12-15"], [3689.6, 3716.0]), now=tr_0300("2026-12-16"))
    assert stored(db) == {"2026-12-14": 3689.6}


def test_a_day_is_not_written_before_the_session_ends(db):
    afternoon = datetime(2026, 12, 15, 20, 0, tzinfo=timezone.utc)    # 15:00 in New York
    prices.store(db, "GC=F", gold(["2026-12-14", "2026-12-15"], [3689.6, 3700.0]), now=afternoon)
    assert "2026-12-15" not in stored(db)


def test_the_completed_day_is_written_the_next_night(db):
    raw = gold(["2026-12-14", "2026-12-15"], [3689.6, 3738.1])
    prices.store(db, "GC=F", raw, now=tr_0300("2026-12-16"))
    assert prices.store(db, "GC=F", raw, now=tr_0300("2026-12-17")) == 1     # New York's Tuesday is over
    assert stored(db)["2026-12-15"] == 3738.1


def test_thanksgiving_2026_is_not_written(db):
    raw = gold(["2026-11-25", "2026-11-26", "2026-11-27"], [3535.8, 3593.7, 3639.6])
    prices.store(db, "GC=F", raw, now=tr_0300("2026-12-01"))
    assert stored(db) == {"2026-11-25": 3535.8, "2026-11-27": 3639.6}


def test_missed_days_are_filled_from_the_recent_answer(db):
    prices.store(db, "GC=F", gold(["2026-12-07"], [3784.8]), now=tr_0300("2026-12-09"))
    days = ["2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-14", "2026-12-15"]
    prices.store(db, "GC=F", gold(days, [3797.1, 3801.8, 3745.8, 3743.7, 3689.6, 3738.1]), now=tr_0300("2026-12-16"))
    assert sorted(stored(db)) == ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-14"]


def test_a_holiday_bar_from_the_nightly_job_is_voided_and_the_loaded_history_is_left_alone(db):
    for day, close, created in [("2025-07-04", 3346.5, "2026-10-29T02:26:00Z"),     # ten-year history, loaded once
                                ("2026-11-25", 3606.5, "2026-11-26T00:00:36Z"),
                                ("2026-11-26", 3593.7, "2026-11-27T00:00:36Z")]:   # nightly job, Thanksgiving
        db.execute("INSERT INTO prices (symbol, date, close, adj_close, currency, source, created_at) "
                   "VALUES ('GC=F', ?, ?, ?, 'USD', 'yahoo', ?)", (day, close, close, created))
    db.commit()
    prices.store(db, "GC=F", gold(["2026-12-14"], [3689.6]), now=tr_0300("2026-12-16"))
    assert db.execute("SELECT date, field, value, reason, status FROM price_corrections WHERE symbol='GC=F'").fetchall() == \
           [("2026-11-26", "void", 1.0, "holiday_bar", "applied")]
    assert "2026-11-26" in stored(db)                                          # the raw row stays
    eff = stored(db, view="prices_effective")
    assert "2026-11-26" not in eff and eff["2025-07-04"] == 3346.5 and eff["2026-11-25"] == 3606.5
    prices.store(db, "GC=F", gold(["2026-12-14"], [3689.6]), now=tr_0300("2026-12-17"))
    assert db.execute("SELECT COUNT(*) FROM price_corrections WHERE symbol='GC=F'").fetchone()[0] == 1   # once only


def test_stocks_keep_the_17_00_rule(db):
    after_17 = datetime(2026, 12, 15, 22, 30, tzinfo=timezone.utc)            # 17:30 in New York
    before_17 = datetime(2026, 12, 15, 21, 30, tzinfo=timezone.utc)           # 16:30 in New York
    raw = chart(["2026-12-14", "2026-12-15"], [70.0, 71.0], symbol="KO")
    prices.store(db, "KO", raw, now=before_17)
    assert stored(db, "KO") == {"2026-12-14": 70.0}
    prices.store(db, "KO", raw, now=after_17)
    assert stored(db, "KO") == {"2026-12-14": 70.0, "2026-12-15": 71.0}


@pytest.mark.parametrize("symbol", ["BZ=F", "SI=F", "SPY"])
def test_the_holiday_rule_is_for_gc_f_only(db, symbol):
    raw = chart(["2026-11-25", "2026-11-26", "2026-11-27"], [10.0, 10.1, 10.2], symbol=symbol)
    prices.store(db, symbol, raw, now=tr_0300("2026-12-01"))
    assert "2026-11-26" in stored(db, symbol)
    assert not prices.no_session(symbol, "2026-11-26") and prices.no_session("GC=F", "2026-11-26")


def test_other_symbols_get_no_holiday_void(db):
    db.execute("INSERT INTO prices (symbol, date, close, adj_close, currency, source, created_at) "
               "VALUES ('BZ=F', '2026-11-26', 62.0, 62.0, 'USD', 'yahoo', '2026-11-27T00:00:36Z')")
    db.commit()
    prices.store(db, "BZ=F", chart(["2026-12-14"], [61.0], symbol="BZ=F"), now=tr_0300("2026-12-16"))
    assert db.execute("SELECT COUNT(*) FROM price_corrections").fetchone()[0] == 0


@pytest.mark.parametrize("year, days", [
    (2026, ["01-01", "01-19", "02-16", "04-03", "05-25", "06-19", "07-03", "09-07", "11-26", "12-25"]),
    (2027, ["01-01", "01-18", "02-15", "03-26", "05-31", "06-18", "07-05", "09-06", "11-25", "12-24"]),
    (2021, ["01-01", "01-18", "02-15", "04-02", "05-31", "07-05", "09-06", "11-25", "12-24"]),   # no Juneteenth before 2022
])
def test_us_market_holidays_by_rule(year, days):
    assert sorted(us_holidays.us_market_holidays(year)) == [date.fromisoformat(f"{year}-{d}") for d in days]


def test_a_saturday_new_year_is_not_moved_to_friday():
    assert not us_holidays.is_us_market_holiday("2021-12-31")                # 1 January 2022 was a Saturday


@pytest.mark.parametrize("day", ["2026-11-27", "2025-11-28", "2025-12-24", "2025-12-31", "2025-07-03", "2026-12-24",
                                 "2026-12-31", "2024-12-24", "2018-12-31"])
def test_a_shortened_session_is_a_trading_day(day):
    """Early-close days that settle (day after Thanksgiving, 24 and 31 December, 3 July) are not holidays."""
    assert not us_holidays.is_us_market_holiday(day)


@pytest.mark.parametrize("day", ["2020-07-03", "2021-12-24", "2026-07-03"])
def test_an_observed_holiday_on_a_friday_has_no_session(day):
    """4 July or Christmas on a Saturday: the Friday before has no settlement (and no Yahoo bar)."""
    assert us_holidays.is_us_market_holiday(day)


def test_the_friday_after_thanksgiving_is_written(db):
    raw = gold(["2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30"], [3535.8, 3593.7, 3639.6, 3665.8])
    prices.store(db, "GC=F", raw, now=tr_0300("2026-12-02"))
    assert stored(db) == {"2026-11-25": 3535.8, "2026-11-27": 3639.6, "2026-11-30": 3665.8}
