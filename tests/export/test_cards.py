"""The card files for Decision Desk's "Ajan" page (decision-desk AJAN_PLANI.md; docs/EXPORT_CARDS_PLAN.md)."""

import json

import pytest

from shared.export import __main__ as cli
from shared.export import allowlist, cards, run
from tests.export.test_export import MONDAY_0005, SUNDAY_NOON, add_run, add_stock, chain_week


def entry(db, sid, date, thesis, grade=None, lynch=None):
    db.execute("INSERT INTO card_entries (stock_id, date, record, who, grade, lynch_type, thesis_status, created_at) "
               "VALUES (?, ?, 'fundamental', 'agent_3', ?, ?, ?, 'x')", (sid, date, grade, lynch, thesis))
    db.commit()


def ask(db, sid, year, figure, created, status="open"):
    db.execute("INSERT INTO missing_data (stock_id, year, figure, status, created_at) VALUES (?, ?, ?, ?, ?)",
               (sid, year, figure, status, created))
    db.commit()


def setup(db):
    ko = add_stock(db, "KO", grade="mid", status="watching", in_portfolio="yes")
    db.execute("UPDATE stocks SET exchange = 'NYSE', sector = 'Consumer Staples', lynch_type = 'stalwart', "
               "last_entry = '2026-11-12' WHERE id = ?", (ko,))
    db.commit()
    entry(db, ko, "2026-10-01", "watch")
    entry(db, ko, "2026-11-12", "intact")
    entry(db, ko, "2026-11-20", None)                     # a note: no thesis status, the last one stays
    add_stock(db, "FCX", grade=None, status="candidate", in_portfolio="no")
    return ko


def test_cards_follow_the_contract(db, env):
    setup(db)
    run.sunday(SUNDAY_NOON)
    doc = json.loads(cards.path().read_text())
    assert cards.path() == env["drive"] / "Export" / "cards" / "latest.json"
    assert tuple(doc) == allowlist.CARDS_TOP and doc["sample"] is False
    assert (doc["week"], doc["final"], doc["backfilled"]) == ("2026-W49", False, False)
    assert doc == cards.read("2026-W49")                  # latest.json = the newest weekly card file
    assert doc["cards"] == [
        {"ticker": "FCX", "company": "FCX Inc", "exchange": None, "sector": None, "status": "candidate", "grade": None,
         "lynch_type": None, "thesis_status": None, "last_entry": None, "missing": []},
        {"ticker": "KO", "company": "KO Inc", "exchange": "NYSE", "sector": "Consumer Staples", "status": "watching",
         "grade": "mid", "lynch_type": "stalwart", "thesis_status": "intact", "last_entry": "2026-11-12", "missing": []},
    ]


def test_cards_never_carry_the_portfolio(db, env):
    setup(db)
    run.final(MONDAY_0005)
    text = cards.path().read_text()
    for word in ("in_portfolio", "holdings", "added_by", "yes"):
        assert word not in text


def test_written_even_without_a_counter_run_and_only_when_changed(db, env):
    setup(db)
    assert run.sunday(SUNDAY_NOON) is None                # no chain this week: no weekly file, the cards still go out
    first = cards.path().read_text()
    run.sunday(SUNDAY_NOON)
    assert cards.path().read_text() == first              # same cards: file untouched (no new generated_at)
    db.execute("UPDATE stocks SET grade = 'weak' WHERE ticker = 'KO'")
    db.commit()
    chain_week(db)
    run.final(MONDAY_0005)
    assert [c["grade"] for c in cards.read()["cards"]] == [None, "weak"]


@pytest.mark.parametrize("change", [
    lambda d: d["cards"][0].update(in_portfolio="yes"),
    lambda d: d["cards"][0].update(grade="AL"),
    lambda d: d["cards"][0].update(status=None),
    lambda d: d.update(sample=True),
    lambda d: d["cards"][0].update(missing=None),
    lambda d: d["cards"][0].update(missing=[{"figure": "secret", "year": "2025", "since": "2026-12-01"}]),
    lambda d: d["cards"][0].update(missing=[{"figure": "debt", "year": "2025", "since": "2026-12-01", "value": 1}]),
    lambda d: d.update(week="2026-49"),
])
def test_a_card_outside_the_contract_is_refused(db, env, change):
    setup(db)
    conn = run.connect()
    try:
        doc = cards.build(conn, "2026-W49", final=False, now=SUNDAY_NOON)
    finally:
        conn.close()
    change(doc)
    with pytest.raises(allowlist.ExportError):
        cards.write(doc)
    assert not cards.path().exists()


# --- weekly files and missing figures (docs/EXPORT_CARDS_PLAN.md) ------------------------------------------------------------------

def test_final_week_and_latest(db, env):
    setup(db)
    run.sunday(SUNDAY_NOON)
    chain_week(db)
    run.final(MONDAY_0005)
    assert cards.read("2026-W49")["final"] is True
    assert cards.written_weeks() == ["2026-W49"] and cards.read() == cards.read("2026-W49")
    db.execute("UPDATE stocks SET grade = 'weak' WHERE ticker = 'KO'")
    db.commit()
    run.final(MONDAY_0005)                                # a final card file is never written again
    assert [c["grade"] for c in cards.read("2026-W49")["cards"]] == [None, "mid"]


def test_open_questions_follow_the_wednesday_rule(db, env):
    ko = setup(db)
    fcx = db.execute("SELECT id FROM stocks WHERE ticker = 'FCX'").fetchone()[0]
    old = add_stock(db, "OLD", grade="weak", status="archived", in_portfolio="no")
    ask(db, ko, "2025", "interest", "2026-01-02T10:00:00Z")             # watched: kept however old
    ask(db, ko, "2024", "capex", "2026-11-02T10:00:00Z")                 # answered by a user figure below
    ask(db, ko, "2023", "debt", "2026-11-02T10:00:00Z", status="tag_added")
    ask(db, fcx, "2025", "cash", "2026-11-09T10:00:00Z")                # candidate, 27 days old: kept
    ask(db, fcx, "2024", "cash", "2026-11-07T10:00:00Z")                # candidate, 29 days old: dropped
    ask(db, old, "2025", "net", "2026-12-01T10:00:00Z")                 # archived: never listed
    db.execute("INSERT INTO financials (stock_id, period_end, period_type, figure, value, source, created_at) "
               "VALUES (?, '2024', 'annual', 'capex', 1.0, 'user', 'x')", (ko,))
    db.commit()
    run.sunday(SUNDAY_NOON)
    by = {c["ticker"]: c["missing"] for c in cards.read()["cards"]}
    assert by["KO"] == [{"figure": "interest", "year": "2025", "since": "2026-01-02"}]
    assert by["FCX"] == [{"figure": "cash", "year": "2025", "since": "2026-11-09"}]
    assert by["OLD"] == []


def test_backfill_writes_card_weeks_from_the_entries(db, env):
    ko = setup(db)
    entry(db, ko, "2026-11-25", None, grade="solid", lynch="stalwart")
    add_run(db, "counter", "2026-11-18T06:00:00Z", "2026-11-18T06:00:02Z")   # first Counter run: 2026-W47
    first = cards.path("2026-W48")
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_text('{"keep": true}')                     # an existing file is never touched
    out = run.backfill(now=MONDAY_0005)
    assert "Card files: 2 week(s) (2026-W47…2026-W49)" in out
    assert first.read_text() == '{"keep": true}'
    w47 = cards.read("2026-W47")
    assert (w47["final"], w47["backfilled"]) == (True, True)
    assert [c["ticker"] for c in w47["cards"]] == ["KO"]                 # FCX has no entry yet: absent
    assert w47["cards"][0] == {"ticker": "KO", "company": "KO Inc", "exchange": "NYSE", "sector": "Consumer Staples",
                                    "status": None, "grade": None, "lynch_type": None, "thesis_status": "intact",
                                    "last_entry": "2026-11-20", "missing": None}
    w49 = cards.read("2026-W49")["cards"][0]
    assert (w49["grade"], w49["lynch_type"], w49["thesis_status"], w49["last_entry"]) == ("solid", "stalwart", "intact", "2026-11-25")


def test_cli_cards(db, env, capsys):
    setup(db)
    assert cli.main(["--cards", "--dry"]) == 0
    assert "2 card(s)" in capsys.readouterr().out and not cards.path().exists()
    assert cli.main(["--cards"]) == 0
    assert len(cards.read()["cards"]) == 2 and cards.written_weeks() == [cards.read()["week"]]
