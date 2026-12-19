"""shared/prices/tcmb_fx.py: USD/TRY from EVDS TP.DK.USD.S, dated by the day the rate is valid. No network.

The fixture is EVDS' real answer for 2026-09-01 … 2026-12-18 (one query, fetched 2026-12-19; it holds no key). LATER is the same
day's real answer for 19–21 December: Friday 18 December's published rate already shown under Monday 21 December."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from shared.prices import inflation, tcmb_fx

FIXTURE = (Path(__file__).parent / "fixtures" / "evds_usd_s_20260901_20261218.json").read_text()
LATER = [{"Tarih": "19-12-2026", "TP_DK_USD_S": None}, {"Tarih": "20-12-2026", "TP_DK_USD_S": None},
         {"Tarih": "21-12-2026", "TP_DK_USD_S": "51.32410000"}]
# TCMB's daily table (kurlar/YYYYMM/DDMMYYYY.xml, ForexSelling), fetched 2026-12-19: publication day → value
DAILY_TABLE = {"2026-09-01": 48.2759, "2026-10-27": 49.7892, "2026-10-30": 49.8644, "2026-11-16": 50.3942, "2026-12-18": 51.3241}


def _iso(evds):
    d, m, y = evds.split("-")
    return f"{y}-{m}-{d}"


class Fake:
    """EVDS stand-in: answers only the asked range, like EVDS."""

    def __init__(self, text=None, error=None):
        self.text, self.error, self.calls = text, error, []

    def __call__(self, url, headers=None, timeout=30):
        self.calls.append((url, headers))
        if self.error:
            raise self.error
        if self.text is not None:
            return self.text
        q = dict(p.split("=", 1) for p in url.split("/")[-1].split("&"))
        lo, hi = _iso(q["startDate"]), _iso(q["endDate"])
        items = [i for i in json.loads(FIXTURE)["items"] + LATER if lo <= _iso(i["Tarih"]) <= hi]
        return json.dumps({"totalCount": len(items), "items": items})


def at(day, hour=8):  # a Turkey-time moment as UTC (Turkey is UTC+3 all year)
    y, m, d = map(int, day.split("-"))
    return datetime(y, m, d, hour - 3, 0, tzinfo=timezone.utc)


def rows(db, symbol=tcmb_fx.SYMBOL):
    return db.execute("SELECT date, close, currency, source FROM prices WHERE symbol=? ORDER BY date", (symbol,)).fetchall()


def stored(db):
    return {d: c for d, c, *_ in rows(db)}


def test_backfill_is_one_query_with_the_key_in_the_header_only(db):
    get = Fake()
    new, problems = tcmb_fx.update(db, get=get, key="SECRET123", span=tcmb_fx.BACKFILL)
    assert (new, problems) == (78, [])
    assert len(get.calls) == 1
    url, headers = get.calls[0]
    assert headers == {"key": "SECRET123"} and "SECRET123" not in url
    assert "series=TP.DK.USD.S" in url and "startDate=01-09-2026" in url and "endDate=18-12-2026" in url and "frequency=1" in url
    assert all(cur == "TRY" and src == "tcmb_evds" for _, _, cur, src in rows(db))


def test_a_day_holds_the_rate_published_on_the_previous_bulletin_day(db):
    tcmb_fx.update(db, get=Fake(), key="k", span=("2026-09-01", "2026-12-21"))
    s = stored(db)
    assert s["2026-09-02"] == DAILY_TABLE["2026-09-01"]
    assert s["2026-10-28"] == s["2026-10-30"] == DAILY_TABLE["2026-10-27"]   # no table on the 28th (eve) or 29th (holiday)
    assert s["2026-11-02"] == DAILY_TABLE["2026-10-30"]                       # Friday's table is Monday's rate
    assert s["2026-11-17"] == DAILY_TABLE["2026-11-16"]
    assert s["2026-12-21"] == DAILY_TABLE["2026-12-18"]
    assert s["2026-09-01"] == 48.2613 and s["2026-12-18"] == 51.3053


def test_no_row_for_weekends_or_the_holiday(db):
    tcmb_fx.update(db, get=Fake(), key="k", span=tcmb_fx.BACKFILL)
    days = set(stored(db))
    assert "2026-10-29" not in days and "2026-10-28" in days
    assert not [d for d in days if datetime.fromisoformat(d).weekday() >= 5]


def test_a_weekend_value_is_refused_and_reported(db):
    text = json.dumps({"items": [{"Tarih": "19-12-2026", "TP_DK_USD_S": "51.40"}]})   # a Saturday
    new, problems = tcmb_fx.update(db, get=Fake(text), key="k", span=("2026-12-14", "2026-12-20"))
    assert new == 0 and "weekend" in problems[0] and rows(db) == []


def test_yahoo_rows_are_never_touched(db):
    db.execute("INSERT INTO prices (symbol, date, close, adj_close, currency, source, created_at) "
               "VALUES ('TRY=X', '2026-10-17', 49.6, 49.6, 'TRY', 'yahoo', 'x')")
    tcmb_fx.update(db, get=Fake(), key="k", span=tcmb_fx.BACKFILL)
    assert db.execute("SELECT date, close, source FROM prices WHERE symbol='TRY=X'").fetchall() == [("2026-10-17", 49.6, "yahoo")]


def test_the_morning_run_stores_today_which_is_yesterdays_published_rate(db):
    tcmb_fx.update(db, get=Fake(), key="k", span=("2026-09-01", "2026-12-17"))
    get = Fake()
    new, problems = tcmb_fx.update(db, get=get, key="k", now=at("2026-12-18"))         # Friday 08:00
    assert "startDate=18-12-2026" in get.calls[0][0] and "endDate=18-12-2026" in get.calls[0][0]
    assert (new, problems) == (1, []) and stored(db)["2026-12-18"] == 51.3053          # Thursday's table


def test_a_later_day_already_shown_by_evds_is_not_stored_early(db):
    tcmb_fx.update(db, get=Fake(), key="k", span=tcmb_fx.BACKFILL)
    get = Fake()
    assert tcmb_fx.update(db, get=get, key="k", now=at("2026-12-19")) == (0, [])        # Saturday: asks 19 Dec only
    assert "endDate=19-12-2026" in get.calls[0][0] and "2026-12-21" not in stored(db)


def test_the_monday_run_stores_monday_and_nothing_for_the_weekend(db):
    tcmb_fx.update(db, get=Fake(), key="k", span=tcmb_fx.BACKFILL)
    get = Fake()
    assert tcmb_fx.update(db, get=get, key="k", now=at("2026-12-21")) == (1, [])
    assert "startDate=19-12-2026" in get.calls[0][0] and "endDate=21-12-2026" in get.calls[0][0]
    assert [d for d in stored(db) if d > "2026-12-18"] == ["2026-12-21"]


def test_a_gap_longer_than_ten_days_is_filled_without_skipping(db):
    tcmb_fx.update(db, get=Fake(), key="k", span=("2026-09-01", "2026-11-20"))       # last stored: Friday 20 November
    get = Fake()
    new, problems = tcmb_fx.update(db, get=get, key="k", now=at("2026-12-21"))         # a month later
    assert len(get.calls) == 1 and "startDate=21-11-2026" in get.calls[0][0] and "endDate=21-12-2026" in get.calls[0][0]
    assert (new, problems) == (21, [])                                                 # every weekday 23 Nov … 21 Dec
    expected = {d for d in (_iso(i["Tarih"]) for i in json.loads(FIXTURE)["items"] + LATER if i["TP_DK_USD_S"])
                if "2026-11-21" <= d <= "2026-12-21"}
    assert expected <= set(stored(db))


def test_nothing_is_asked_when_today_is_already_stored(db):
    tcmb_fx.update(db, get=Fake(), key="k", span=tcmb_fx.BACKFILL)
    get = Fake()
    assert tcmb_fx.update(db, get=get, key="k", now=at("2026-12-18")) == (0, []) and get.calls == []


def test_a_stored_day_is_never_overwritten_and_a_change_is_reported(db):
    tcmb_fx.update(db, get=Fake(), key="k", span=tcmb_fx.BACKFILL)
    text = json.dumps({"items": [{"Tarih": "18-12-2026", "TP_DK_USD_S": "51.9999"}]})
    new, problems = tcmb_fx.update(db, get=Fake(text), key="k", span=("2026-12-18", "2026-12-18"))
    assert new == 0 and "kept, not overwritten" in problems[0] and stored(db)["2026-12-18"] == 51.3053


def test_a_jump_of_more_than_five_percent_is_refused(db):
    tcmb_fx.update(db, get=Fake(), key="k", span=tcmb_fx.BACKFILL)
    text = json.dumps({"items": [{"Tarih": "21-12-2026", "TP_DK_USD_S": "60.0"}]})
    new, problems = tcmb_fx.update(db, get=Fake(text), key="k", span=("2026-12-21", "2026-12-21"))
    assert new == 0 and "more than 5%" in problems[0]


def test_a_day_outside_the_asked_range_is_refused(db):
    text = json.dumps({"items": [{"Tarih": "01-08-2026", "TP_DK_USD_S": "47.0"}]})
    new, problems = tcmb_fx.update(db, get=Fake(text), key="k", span=("2026-09-01", "2026-09-30"))
    assert new == 0 and "outside the asked range" in problems[0]


def test_no_key_means_no_request(db):
    get = Fake()
    new, problems = tcmb_fx.update(db, get=get, key="", span=tcmb_fx.BACKFILL)
    assert new == 0 and get.calls == [] and "no EVDS_API_KEY" in problems[0]


def test_an_evds_error_writes_nothing_and_never_shows_the_key(db):
    get = Fake(error=inflation.InflationError("evds3.tcmb.gov.tr answered HTTP 403"))
    new, problems = tcmb_fx.update(db, get=get, key="SECRET123", span=tcmb_fx.BACKFILL)
    assert new == 0 and rows(db) == [] and "HTTP 403" in problems[0] and "SECRET123" not in problems[0]


@pytest.mark.parametrize("text, words", [("<html>login</html>", "did not answer with JSON"), ('{"x": 1}', "no `items` list"),
                                         ('{"items": [{"Tarih": "2026-12", "TP_DK_USD_S": "1"}]}', "not a daily date")])
def test_an_odd_answer_writes_nothing(db, text, words):
    new, problems = tcmb_fx.update(db, get=Fake(text), key="k", span=tcmb_fx.BACKFILL)
    assert new == 0 and words in problems[0] and rows(db) == []
