"""F1 + F2: the monthly comparison block (first Sunday), the yearly block (January), and the weekly block without them."""

import pytest

from agents.portfolio import compare, run
from shared import summary
from tests.portfolio.helpers import do, freeze, price, prices, stock


def _cpi(db, symbol, rows):
    for month, v in rows:
        db.execute("INSERT INTO prices (symbol, date, close, adj_close, currency, source, created_at) "
                   "VALUES (?, ?, ?, ?, 'index', 'test', 'x')", (symbol, month, v, v))
    db.commit()


@pytest.fixture
def world(db, monkeypatch):
    stock(db, "X")
    days = ["2026-06-01", "2026-06-30", "2026-07-31", "2026-08-31", "2026-09-30", "2026-10-30", "2026-11-30", "2026-12-04"]
    prices(db, "X", [(d, c) for d, c in zip(days, [50, 52, 55, 54, 58, 60, 62, 63])])
    prices(db, "SPY", [(d, c) for d, c in zip(days, [500, 505, 490, 495, 500, 480, 510, 512])])
    prices(db, "GC=F", [(d, c) for d, c in zip(days, [2000] * 8)])
    _cpi(db, "US_CPI", [("2025-10-01", 300.0), ("2026-05-01", 306.0), ("2026-10-01", 309.06)])
    _cpi(db, "TR_TUFE", [("2025-10-01", 100.0), ("2026-05-01", 115.0), ("2026-09-01", 120.0), ("2026-10-01", 123.0)])
    for d, total in (("2026-06-01", 100000.0), ("2026-11-15", 130000.0)):
        db.execute("INSERT INTO other_assets (kind, date, total_try, usdtry, created_at) VALUES ('bes', ?, ?, 40, 'x')", (d, total))
    db.commit()
    freeze(monkeypatch, "2026-06-01")
    do("bought", "20", "X", "50", "2026-06-01")  # $1,000


def test_the_monthly_block_compares_both_buckets_and_counts_the_months(db, world):
    text = "\n".join(compare.monthly_block(db, "2026-12-06"))
    assert text.startswith("MONTHLY COMPARISON · 2026-12 (closes of 2026-12-04)")
    assert "Dollar bucket (stocks): $1,260 · put in $1,000" in text
    assert "SPY $1,024 (+2.4%)" in text                       # $1,000 into SPY at 500 → 512
    assert "US inflation $1,010 (+1.0%)" in text              # CPI 306 (May, the last month on the buy day) → 309.06
    assert "You vs SPY: +$236" in text and "You vs US inflation: +$250" in text
    assert "Month 7 of 60 since your first buy (2026-06-01)" in text
    assert "SPY fell in 2 of the last 12 months: 2026-07 -3.0% · 2026-10 -4.0%" in text  # month-end closes, dividends in
    assert "BES (TL): 100,000 → 130,000 TL (2026-06-01 → 2026-11-15, +30.0%, payments included) · TÜFE over the same months +7.0%" in text
    assert "TÜFE (TCMB EVDS TP.TUKFIY2025.GENEL) 2026-10: index 123.00 · month +2.50% · year +23.00%" in text
    assert compare.CONTEXT in text


def test_no_buy_yet_says_so_and_still_shows_inflation(db):
    text = "\n".join(compare.monthly_block(db, "2026-12-06"))
    assert "No buy yet" in text and "US inflation (FRED CPIAUCNS): no figure stored yet" in text


def test_the_yearly_block_in_january(db):
    for sym, a, b in (("SPY", 500, 550), ("GC=F", 2000, 2600), ("TRY=X", 40, 44), ("XU100.IS", 10000, 13200),
                      ("BTC-USD", 90000, 81000)):
        price(db, sym, "2025-12-31", a)
        price(db, sym, "2026-12-31", b)
    _cpi(db, "US_CPI", [("2025-12-01", 300.0), ("2026-12-01", 309.0)])
    _cpi(db, "TR_TUFE", [("2025-11-01", 100.0), ("2026-11-01", 130.0)])
    text = "\n".join(compare.yearly_block(db, "2027-01-03"))
    assert text.startswith("THE YEAR 2026 (information only)")
    assert "SPY (dividends in) +10.0% · Gold +30.0% · BIST 100 in $ +20.0% · USD/TRY +10.0% · Bitcoin -10.0%" in text
    assert "TÜFE +30.0% (to 2026-11) · US inflation +3.0%" in text


def test_the_blocks_come_only_on_the_first_sunday_and_the_yearly_one_in_january(db):
    assert compare.blocks(db, "2026-12-13") == []
    first = "\n".join(compare.blocks(db, "2026-12-06"))
    assert "MONTHLY COMPARISON" in first and "THE YEAR" not in first
    january = "\n".join(compare.blocks(db, "2027-01-03"))
    assert "MONTHLY COMPARISON" in january and "THE YEAR 2026" in january
    assert "MONTHLY COMPARISON" in "\n".join(summary.build(db, "2027-01-03"))
    assert "MONTHLY COMPARISON" not in "\n".join(summary.build(db, "2027-01-10"))


def test_the_weekly_block_keeps_value_and_weights_only(db, world, monkeypatch):
    freeze(monkeypatch, "2026-12-06")
    text = run.weekly(db)
    assert "Value $1,260" in text and "X 20 @ $50.00" in text
    assert "Same money" not in text and "You vs SPY" not in text


def test_print_only_command(db, world, capsys):
    assert compare.main(["--day", "2026-12-13"]) == 0
    assert "not the first Sunday" in capsys.readouterr().out
    assert compare.main(["--day", "2026-12-13", "--force"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("MONTHLY COMPARISON · 2026-12") and "THE YEAR 2025" in out


def test_a_missing_close_is_never_counted_as_zero(db, world):
    # live test 2026-12-13: on 2027-01-01 the last close was too old, and the block said "$0 · return -99.4%"
    text = "\n".join(compare.monthly_block(db, "2027-01-03"))
    assert "Dollar bucket (stocks): no recent close for X on 2027-01-01 · put in $1,000" in text
    assert "Dollar bucket (stocks): $0" not in text and "-99" not in text and "-100" not in text
    assert "Same money" not in text and "You vs" not in text
    assert "Month 8 of 60" in text


def test_the_portfolio_block_shows_no_return_without_a_close(db, world):
    text = run.on_demand(db, "2027-01-03")
    assert "Value $0 (without X: no recent close)" in text
    assert "Return so far: — (waits for the missing close)" in text and "-100" not in text
