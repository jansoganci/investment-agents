"""Exercise the actual Telegram-facing commands with temporary cards, SQLite and a fake model."""
from shared import commands, drive, notify
from shared.ai.fake import FakeAI
from shared.commands import kpis, stocks
from tests.analysis.test_ai_parts import handler
from tests.fixtures.loader import FixtureSources


def test_analyze_and_read_only_card_show_the_same_kpis(db, monkeypatch):
    fake = FakeAI(handler()).install(monkeypatch)
    src = FixtureSources()
    monkeypatch.setattr(stocks, "SOURCES", src)
    code, preview = commands.run(["analyze", "NVDA"])
    assert code == 0 and "estimated cost" in preview and "23 KPIs" not in preview and not fake.calls
    code, reply = commands.run(["analyze", "NVDA", "--yes"])
    assert code == 0 and "Company AI audit" in reply and "Decision Desk · 23 KPIs" in reply, reply[:300]
    assert "19 Moat · technology" in reply and "23 Average" in reply
    assert len(reply) <= notify.MAX_LEN
    path = drive.find_card("NVDA")
    before = (len(fake.calls), len(src.calls), path.read_bytes(), db.execute("SELECT count(*) FROM runs").fetchone())
    code, saved = commands.run(["card", "NVDA"])
    assert code == 0 and "Drive:" in saved
    assert saved.split("Decision Desk ·", 1)[1] == reply.split("Decision Desk ·", 1)[1]
    assert before == (len(fake.calls), len(src.calls), path.read_bytes(), db.execute("SELECT count(*) FROM runs").fetchone())


def test_annual_card_partial_windows_and_distinct_statuses():
    annual = {"end": "2026-09-03", "gross_margin": .8072, "no_dividend": True, "current_ratio": 3.31}
    comparison = {"annual": [annual], "ttm": None, "debt_state": "net_cash", "conversion_3y": .6111,
                  "growth": [{"years": 5, "eps": .7062}, {"years": 1, "eps": 0}, {"years": 3, "shares": -.025}]}
    data = {"comparison": comparison, "measures": {"eps": {"value": 99}}, "price": {
        "as_of": "2026-12-16", "price": 100, "pe": 11.17, "peg": "not_computed",
        "lynch_dividend_ratio": 500, "fcf_yield_latest": .0607, "fcf_yield": .0202}}
    text = kpis.summary(data, ("2026-12-17", "none", "none", "no_claim"))
    for expected in ("Fiscal year ending 2026-09-03", "3 EPS 0.00% / n/a / 70.62%", "5 Gross 80.72%",
                     "3 fiscal years 61.11% · last 12 months n/a", "net cash", "13 Current ratio 3.31x",
                     "n/a / -2.50% / n/a", "no dividend", "not identified · no claim · 2026-12-17",
                     "Price date 2026-12-16", "20 P/E 11.17x · 21 PEG n/a", "22 Latest 6.07% · 23 Average 2.02%"):
        assert expected in text
    assert "500" not in text and "9900" not in text
    data["price"]["price"] = 0
    assert "20 P/E n/a" in kpis.summary(data, None)


def test_ttm_missing_cells_are_not_filled_from_annual_or_grading():
    c = {"annual": [{"end": "2025-12-31", "interest_cover": 42}], "debt_state": "negative_fcf",
         "ttm": {"end": "2026-09-30", "no_dividend": False, "dividend_payout": None}, "conversion_ttm": 0}
    text = kpis.summary({"comparison": c, "price": {"pe": 19.5}}, None)
    for expected in ("Last 12 months ending 2026-09-30", "last 12 months 0.00%", "negative FCF",
                     "12 Interest cover n/a", "17 Dividends/adjusted FCF n/a", "20 P/E n/a"):
        assert expected in text
    assert "No comparison series saved" in kpis.summary({"measures": {}}, None)
    assert "out of scope" in kpis.summary({"out_of_scope": "bank"}, None)


def test_oversize_message_keeps_the_warning_and_points_to_card(db):
    message = "warning " * 460 + "AUDIT FAILED"
    data = {"comparison": {"annual": [{"end": "2026-09-03"}]}}
    text = kpis.with_summary(message, db, 1, data, "TEST")
    assert text.startswith(message) and "card TEST" in text and len(text) < notify.MAX_LEN
