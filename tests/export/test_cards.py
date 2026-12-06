"""cards/latest.json for Decision Desk's "Ajan" page (decision-desk AJAN_PLANI.md)."""

import json

import pytest

from shared.export import __main__ as cli
from shared.export import allowlist, cards, run
from tests.export.test_export import MONDAY_0005, SUNDAY_NOON, add_stock, chain_week


def entry(db, sid, date, thesis):
    db.execute("INSERT INTO card_entries (stock_id, date, record, who, thesis_status, created_at) "
               "VALUES (?, ?, 'fundamental', 'agent_3', ?, 'x')", (sid, date, thesis))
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
    assert doc["cards"] == [
        {"ticker": "FCX", "company": "FCX Inc", "exchange": None, "sector": None, "status": "candidate", "grade": None,
         "lynch_type": None, "thesis_status": None, "last_entry": None},
        {"ticker": "KO", "company": "KO Inc", "exchange": "NYSE", "sector": "Consumer Staples", "status": "watching",
         "grade": "mid", "lynch_type": "stalwart", "thesis_status": "intact", "last_entry": "2026-11-12"},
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
])
def test_a_card_outside_the_contract_is_refused(db, env, change):
    setup(db)
    conn = run.connect()
    try:
        doc = cards.build(conn)
    finally:
        conn.close()
    change(doc)
    with pytest.raises(allowlist.ExportError):
        cards.write(doc)
    assert not cards.path().exists()


def test_cli_cards(db, env, capsys):
    setup(db)
    assert cli.main(["--cards", "--dry"]) == 0
    assert "2 card(s)" in capsys.readouterr().out and not cards.path().exists()
    assert cli.main(["--cards"]) == 0
    assert len(cards.read()["cards"]) == 2
