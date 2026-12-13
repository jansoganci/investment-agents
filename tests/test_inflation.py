"""shared/prices/inflation.py: US CPI (FRED) and TÜFE (EVDS) as monthly rows in `prices`, and their changes."""

import json

import pytest

from shared import prices
from shared.prices import inflation

FRED = "observation_date,CPIAUCNS\n2025-10-01,324.0\n2025-11-01,324.5\n2025-12-01,.\n" \
       "2024-11-01,316.0\n"
EVDS = json.dumps({"totalCount": 3, "items": [
    {"Tarih": "2025-10", "TP_TUKFIY2025_GENEL": "120.00", "UNIXTIME": {"$numberLong": "1"}},
    {"Tarih": "2025-11", "TP_TUKFIY2025_GENEL": "121.20"},
    {"Tarih": "2025-12", "TP_TUKFIY2025_GENEL": None}]})


class Answers:
    def __init__(self):
        self.calls = []

    def __call__(self, url, headers=None, timeout=30):
        self.calls.append((url, headers or {}))
        return FRED if "fred" in url else EVDS


def test_both_indexes_are_stored_monthly_and_the_key_stays_out_of_the_address(db):
    get = Answers()
    new, problems = inflation.update(db, get, key="SECRET123")
    assert problems == [] and new == {"US_CPI": 3, "TR_TUFE": 2}
    evds_url, headers = get.calls[1]
    assert headers == {"key": "SECRET123"} and "SECRET123" not in evds_url and "TP.TUKFIY2025.GENEL" in evds_url
    assert inflation.months(db, "TR_TUFE") == [("2025-10-01", 120.0), ("2025-11-01", 121.2)]
    assert inflation.update(db, get, key="SECRET123")[0] == {"US_CPI": 0, "TR_TUFE": 0}  # never overwritten


def test_changes_use_the_last_month_with_a_value_and_the_same_month_a_year_earlier(db):
    inflation.update(db, Answers(), key="k")
    c = inflation.change(db, "US_CPI")
    assert c["month"] == "2025-11"  # December has no figure yet: not shown as new
    assert c["monthly"] == pytest.approx(324.5 / 324.0 - 1)
    assert c["yearly"] == pytest.approx(324.5 / 316.0 - 1)
    t = inflation.change(db, "TR_TUFE")
    assert t["monthly"] == pytest.approx(0.01) and t["yearly"] is None
    assert "month +1.00% · year —" in inflation.text(db, "TR_TUFE")


def test_no_key_means_no_tufe_and_a_problem_line(db, monkeypatch):
    monkeypatch.delenv("EVDS_API_KEY")
    new, problems = inflation.update(db, Answers())
    assert "TR_TUFE" not in new and problems == ["TR_TUFE: no EVDS_API_KEY in .env (TÜFE is not fetched)"]


def test_an_unknown_layout_is_a_problem_not_a_crash(db):
    def odd(url, headers=None, timeout=30):
        return "date,SOMETHING\n2025-01-01,1\n" if "fred" in url else "<html>login</html>"
    new, problems = inflation.update(db, odd, key="k")
    assert new == {} and len(problems) == 2 and "not JSON" not in problems[1] and "did not answer with JSON" in problems[1]


def test_evds_month_formats():
    assert inflation._month("2025-1") == "2025-01-01"
    assert inflation._month("01-2025") == "2025-01-01"
    assert inflation._month("15-03-2025") == "2025-03-01"


def test_the_nightly_job_names_an_inflation_problem(db, monkeypatch):
    from tests.test_prices import FakeSource
    monkeypatch.delenv("EVDS_API_KEY")
    msg = prices.run_job(db, FakeSource())
    assert "TR_TUFE: no EVDS_API_KEY" in msg


def test_the_yearly_symbols_start_with_two_years(db):
    from tests.test_prices import FakeSource
    src = FakeSource()
    prices.run_job(db, src)
    assert ("XU100.IS", "2y") in src.calls and ("BTC-USD", "2y") in src.calls
