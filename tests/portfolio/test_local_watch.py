"""Confirmed buys affect tracking locally, never the research stream."""
import sqlite3

import pytest

from agents.analysis import card
from shared import commands
from shared.export import cards, rows, run
from tests.export.test_cards import analysis_doc
from tests.export.test_export import add_count, SUNDAY_NOON
from tests.portfolio.helpers import do, freeze, make_card, stock


def state(db):
    return db.execute("SELECT status,in_portfolio,desk_status FROM stocks WHERE ticker='KO'").fetchone()


def exports():
    c = run.connect()
    try:
        return (cards.build(c, "2026-W49", False, now=SUNDAY_NOON),
                rows.build(c, "2026-W49", "2026-12-06", "emtia"))
    finally:
        c.close()


@pytest.mark.parametrize("start", ["candidate", "archived", "watching"])
def test_real_command_keeps_both_exports_identical(db, env, monkeypatch, start):
    from shared import drive

    freeze(monkeypatch, "2026-12-06")
    analysis_doc(db, publish="no")
    db.execute("UPDATE stocks SET status=?, in_portfolio='no'", (start,))
    db.execute("INSERT INTO missing_data(stock_id,year,figure,status,created_at) "
               "SELECT id,'2024','cash','open','2026-01-01' FROM stocks")
    db.commit()
    path = drive.find_card("KO")
    path.write_text(path.read_text().replace("status: watching", "status: " + start))
    add_count(db, "2026-12-06", "stock", "KO", card=1)
    before = exports()
    assert before[1][0]["status"] == start and before[0]["cards"][0]["analysis"]["financials"]
    args = ["bought", "2", "KO", "71"]
    code, preview = commands.run(args)
    assert code == 0 and ("watching locally" in preview) == (start != "watching")
    assert state(db) == (start, "no", start)
    assert do(*args)[0] == 0
    assert state(db) == ("watching", "yes", start)
    assert card.split(path.read_text())[0]["status"] == "watching"
    assert exports() == before
    assert do(*args)[0] != 0
    assert do("sold", "2", "KO", "75")[0] == 0
    assert state(db) == ("watching", "no", start)
    assert exports() == before
    assert do("undo", "2")[0] == 0
    assert state(db) == ("watching", "yes", start)
    assert do("undo", "1")[0] == 0
    assert state(db) == (start, "no", start)
    assert card.split(path.read_text())[0]["status"] == start
    assert exports() == before


def test_undo_of_multiple_buys_and_manual_archive(db, env, monkeypatch):
    freeze(monkeypatch, "2026-12-06")
    stock(db, "KO", status="candidate")
    assert do("bought", "2", "KO", "71")[0] == 0
    assert do("bought", "3", "KO", "72")[0] == 0
    assert do("undo", "1")[0] == 0
    assert state(db) == ("watching", "yes", "candidate")
    assert do("archive", "KO")[0] == 0
    assert state(db) == ("archived", "yes", "archived")
    assert do("undo", "4")[0] == 0
    assert state(db) == ("watching", "yes", "candidate")
    assert do("undo", "2")[0] == 0
    assert state(db) == ("candidate", "no", "candidate")


def test_private_tracking_columns_are_not_readable(db, env):
    c = run.connect()
    try:
        for key in ("status", "manual_status", "auto_watch_from", "in_portfolio"):
            with pytest.raises(sqlite3.DatabaseError):
                c.execute(f"SELECT {key} FROM stocks")
    finally:
        c.close()


def test_card_failure_rolls_back_the_buy_and_tracking(db, env, monkeypatch):
    freeze(monkeypatch, "2026-12-06")
    stock(db, "KO", status="candidate")
    make_card("KO", "KO Inc")
    def fail(*args):
        raise OSError("synthetic write failure")
    monkeypatch.setattr(card, "append", fail)
    try:
        assert do("bought", "1", "KO", "55")[0] != 0
    except OSError:
        pass
    assert state(db) == ("candidate", "no", "candidate")
    assert not db.execute("SELECT 1 FROM holdings").fetchall()


def test_archive_undo_does_not_revive_a_cancelled_buy(db, env, monkeypatch):
    freeze(monkeypatch, "2026-12-06")
    stock(db, "KO", status="candidate")
    assert do("bought", "2", "KO", "71")[0] == 0
    assert do("archive", "KO")[0] == 0
    assert do("undo", "1")[0] == 0
    assert state(db) == ("archived", "no", "archived")
    assert do("undo", "2")[0] == 0
    assert state(db) == ("candidate", "no", "candidate")


def test_upgrade_15_preserves_manual_status_without_backfilling_trades(env):
    from shared import config, db as dbmod
    from shared.db import migrations

    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    c = dbmod._open(path)
    try:
        dbmod.upgrade(c, steps=migrations.STEPS[:15])
        for ticker, status in (("KO", "candidate"), ("ABC", "watching"), ("OLD", "archived")):
            stock(c, ticker, status=status)
        c.execute("UPDATE stocks SET in_portfolio='yes' WHERE ticker='KO'")
        c.commit()
        assert dbmod.upgrade(c) == [16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27]
        assert state(c) == ("candidate", "yes", "candidate")
        assert not c.execute("SELECT id FROM stocks WHERE status != desk_status OR auto_watch_from IS NOT NULL").fetchall()
        assert dbmod.upgrade(c) == []
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        c.close()
