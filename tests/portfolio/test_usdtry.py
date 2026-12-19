"""USD/TRY as agent 4 reads it: Yahoo TRY=X before 2026-09-01, TCMB USDTRY.TCMB from that day."""

from agents.portfolio import compare, value
from agents.portfolio.marketdata import usdtry_closes, usdtry_on, usdtry_point
from tests.portfolio.helpers import do, freeze, price


def test_august_still_uses_yahoo_and_september_uses_tcmb(db):
    price(db, "TRY=X", "2026-08-31", 48.27)
    price(db, "TRY=X", "2026-09-01", 48.28)
    price(db, "USDTRY.TCMB", "2026-09-01", 48.26)
    assert usdtry_on(db, "2026-08-31") == ("2026-08-31", 48.27)
    assert usdtry_on(db, "2026-09-01") == ("2026-09-01", 48.26)
    assert usdtry_closes(db, "2026-09-01") == [("2026-08-31", 48.27), ("2026-09-01", 48.26)]


def test_a_missing_tcmb_friday_does_not_fall_back_to_yahoo(db):
    price(db, "TRY=X", "2026-09-03", 48.43)
    price(db, "TRY=X", "2026-09-04", 48.50)  # Yahoo has the Friday; TCMB does not
    price(db, "USDTRY.TCMB", "2026-09-03", 48.29)
    assert usdtry_on(db, "2026-09-04") == ("2026-09-03", 48.29)


def test_saturday_carries_the_previous_tcmb_rate_not_a_yahoo_weekend_row(db):
    price(db, "TRY=X", "2026-10-16", 49.52)
    price(db, "TRY=X", "2026-10-17", 49.51)
    price(db, "USDTRY.TCMB", "2026-10-16", 49.42)
    assert usdtry_on(db, "2026-10-17") == ("2026-10-16", 49.42)


def test_a_tcmb_holiday_carries_the_previous_valid_rate(db):
    price(db, "TRY=X", "2026-10-29", 49.83)
    price(db, "USDTRY.TCMB", "2026-10-28", 49.79)
    assert usdtry_on(db, "2026-10-29") == ("2026-10-28", 49.79)


def test_after_september_yahoo_alone_is_not_a_rate(db):
    price(db, "TRY=X", "2026-08-31", 48.27)
    price(db, "TRY=X", "2026-10-08", 42.0)
    assert usdtry_on(db, "2026-10-09") is None


def test_gold_and_bes_after_september_refuse_when_tcmb_is_missing(db, monkeypatch):
    freeze(monkeypatch, "2026-10-09")
    price(db, "TRY=X", "2026-10-08", 42.0)
    code, text = do("gold", "1", "4689")
    assert code == 1 and "No USD/TRY rate" in text
    code, text = do("bes", "8670", "245000")
    assert code == 1 and "No USD/TRY rate" in text
    assert db.execute("SELECT COUNT(*) FROM other_assets").fetchone()[0] == 0


def test_stored_bes_rate_is_not_rewritten_when_the_live_rate_changes(db):
    db.execute("INSERT INTO other_assets (kind, date, total_try, usdtry, created_at) "
               "VALUES ('bes', '2026-10-09', 245000, 42.0, 'x')")
    db.commit()
    price(db, "USDTRY.TCMB", "2026-10-09", 49.22)
    w = value.other_assets(db, "2026-10-09")
    assert w.bes_value == 245000 / 42.0
    assert db.execute("SELECT usdtry FROM other_assets").fetchone()[0] == 42.0


def test_september_bist_day_does_not_borrow_an_august_yahoo_rate(db):
    price(db, "TRY=X", "2026-08-31", 48.27)
    price(db, "XU100.IS", "2026-09-04", 14000)
    assert usdtry_point(usdtry_closes(db, "2026-09-04"), "2026-09-04", 10) is None
    assert compare._in_usd(db, "XU100.IS", "2026-09-04") == []


def test_bist_in_dollars_divides_by_the_stitched_rate(db):
    price(db, "XU100.IS", "2025-12-31", 10000)
    price(db, "XU100.IS", "2026-12-31", 13200)
    price(db, "TRY=X", "2025-12-31", 40)
    price(db, "TRY=X", "2026-12-31", 50)
    price(db, "USDTRY.TCMB", "2026-12-31", 44)
    assert compare._in_usd(db, "XU100.IS", "2027-01-15") == [("2025-12-31", 250.0), ("2026-12-31", 300.0)]


def test_reading_the_stitched_rate_does_not_change_yahoo_rows(db):
    price(db, "TRY=X", "2026-10-17", 49.51)
    price(db, "USDTRY.TCMB", "2026-10-16", 49.42)
    before = db.execute("SELECT date, close, source FROM prices WHERE symbol='TRY=X'").fetchall()
    usdtry_on(db, "2026-10-17")
    usdtry_closes(db, "2026-10-17")
    assert db.execute("SELECT date, close, source FROM prices WHERE symbol='TRY=X'").fetchall() == before
