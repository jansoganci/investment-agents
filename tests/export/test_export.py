"""The weekly export for Decision Desk (docs/EXPORT_PLAN.md section 5)."""

import json
import sqlite3
from datetime import UTC, date, datetime

import pytest

from shared import drive
from shared.export import __main__ as cli
from shared.export import allowlist, run, weeks, write
from shared.export.select import pick_run

# 2026-W49 = Monday 2026-11-30 … Sunday 2026-12-06 (Turkey time = UTC+3)
CHAIN_START, CHAIN_END = "2026-12-06T06:00:00Z", "2026-12-06T06:40:00Z"     # Sunday 09:00–09:40 Turkey time
SUNDAY_NOON = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)               # Sunday 12:00 Turkey time
MONDAY_0005 = datetime(2026, 12, 6, 21, 5, tzinfo=UTC)              # Monday 00:05 Turkey time
_cik = [0]


def add_run(db, job, start, end, status="ok"):
    db.execute("INSERT INTO runs (job, started_at, ended_at, status) VALUES (?, ?, ?, ?)", (job, start, end, status))
    db.commit()


def add_count(db, run_at, kind, key, posts=3, rank=1, card=0, label=None, points=None):
    db.execute("INSERT INTO counts (run_at, kind, key, label, posts_7d, posts_30d, rank, has_card, points, created_at) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (run_at, kind, key, label or key, posts, posts + 5, rank, card, points, run_at))
    db.commit()


def add_stock(db, ticker, grade="solid", status="watching", in_portfolio="yes"):
    _cik[0] += 1
    cur = db.execute("INSERT INTO stocks (cik, ticker, company, status, grade, in_portfolio, created_at) VALUES (?, ?, ?, ?, ?, ?, 'x')",
                     (f"{_cik[0]:010d}", ticker, ticker + " Inc", status, grade, in_portfolio))
    db.commit()
    return cur.lastrowid


def add_tag(db, tag, kind, maps_to, exchange, status="confirmed"):
    db.execute("INSERT INTO tags (tag, kind, maps_to, exchange, source, status, created_at) VALUES (?, ?, ?, ?, 'ai', ?, 'x')",
               (tag, kind, maps_to, exchange, status))
    db.commit()


def chain_week(db, rows=True):
    """A normal week: the Sunday chain with its Counter step, and a later Counter run by hand the same day."""
    add_run(db, "sunday", CHAIN_START, CHAIN_END)
    add_run(db, "counter", "2026-12-06T06:00:01Z", "2026-12-06T06:00:03Z")
    if rows:
        add_count(db, "2026-12-06T06:00:02Z", "stock", "FCX", posts=7, rank=1, label="Freeport-McMoRan Inc.", points=2)
        add_count(db, "2026-12-06T06:00:02Z", "stock", "KO", posts=6, rank=None, card=1)
        add_count(db, "2026-12-06T06:00:02Z", "non_us", "2222.SR", posts=4, rank=1, label="Aramco")
        add_count(db, "2026-12-06T06:00:02Z", "non_us", "Fortum", posts=2, rank=2)
        add_count(db, "2026-12-06T06:00:02Z", "commodity", "copper", posts=9, rank=1)
        add_count(db, "2026-12-06T06:00:02Z", "sector", "Materials", posts=5, rank=1)
    add_run(db, "counter", "2026-12-06T15:00:00Z", "2026-12-06T15:00:02Z")
    add_count(db, "2026-12-06T15:00:01Z", "stock", "NVDA", posts=1, rank=1)


def files(env):
    return env["drive"] / "Export" / "candidates"


# --- weeks -------------------------------------------------------------------------------------------------------------------------

def test_iso_weeks_by_turkey_date():
    assert weeks.of(datetime(2026, 12, 6, 20, 30, tzinfo=UTC)) == "2026-W49"   # Sunday 23:30 Turkey time
    assert weeks.of(datetime(2026, 12, 6, 21, 30, tzinfo=UTC)) == "2026-W50"   # Monday 00:30 Turkey time, still Sunday in UTC
    assert weeks.bounds("2026-W49") == ("2026-11-29T21:00:00Z", "2026-12-06T21:00:00Z")
    assert weeks.previous(MONDAY_0005) == "2026-W49"


def test_week_53_belongs_to_december_by_its_thursday():
    assert weeks.monday("2026-W53") == date(2026, 12, 28) and weeks.sunday("2026-W53") == date(2027, 1, 3)
    assert weeks.thursday("2026-W53") == date(2026, 12, 31)
    assert weeks.span("2026-W52", "2027-W01") == ["2026-W52", "2026-W53", "2027-W01"]
    with pytest.raises(ValueError):
        weeks.parse("2027-W53")


# --- picking the run ---------------------------------------------------------------------------------------------------------------

def test_the_chain_counter_wins_over_a_later_hand_run(db):
    chain_week(db)
    pick = pick_run(db, "2026-W49")
    assert (pick.status, pick.run_at, pick.from_chain) == ("ok", "2026-12-06T06:00:02Z", True)
    assert pick.window == ("2026-11-29T06:00:02Z", "2026-12-06T06:00:02Z")


def test_failed_chain_falls_back_to_the_last_counter_run(db):
    add_run(db, "sunday", CHAIN_START, CHAIN_END, status="error")
    add_run(db, "counter", "2026-12-02T10:00:00Z", "2026-12-02T10:00:01Z")
    add_count(db, "2026-12-02T10:00:01Z", "stock", "FCX")
    pick = pick_run(db, "2026-W49")
    assert (pick.status, pick.run_at, pick.from_chain) == ("ok", "2026-12-02T10:00:01Z", False)
    assert pick_run(db, "2026-W49", chain_only=True) is None


def test_no_run_and_empty(db):
    assert pick_run(db, "2026-W49").status == "no_run"
    add_run(db, "counter", "2026-12-02T10:00:00Z", "2026-12-02T10:00:01Z", status="error")
    assert pick_run(db, "2026-W49").status == "no_run"
    add_run(db, "counter", "2026-12-03T10:00:00Z", "2026-12-03T10:00:01Z")
    pick = pick_run(db, "2026-W49")
    assert (pick.status, pick.run_at) == ("empty", "2026-12-03T10:00:00Z")


# --- rows --------------------------------------------------------------------------------------------------------------------------

def test_rows_follow_the_contract(db, env):
    chain_week(db)
    add_stock(db, "KO", grade="mid", status="watching")
    add_tag(db, "Freeport", "company", "FCX", "NYSE")
    add_tag(db, "Aramco", "company", "2222.SR", "Tadawul")
    add_tag(db, "Fortum", "company", None, "Nasdaq Helsinki")
    run.sunday(SUNDAY_NOON)
    doc = json.loads((files(env) / "2026-W49.json").read_text())
    assert tuple(doc) == allowlist.TOP_FIELDS
    assert (doc["status"], doc["final"], doc["backfilled"], doc["sources"]) == ("ok", False, False, ["emtia"])
    by = {r["key"]: r for r in doc["rows"]}
    assert "NVDA" not in by                                            # the hand run after the chain is not the week's value
    assert by["FCX"] == {"kind": "stock", "key": "FCX", "ticker": "FCX", "exchange": "NYSE", "label": "Freeport-McMoRan Inc.",
                         "posts_7d": 7, "rank": 1, "has_card": False, "grade": None, "status": None, "source": "emtia"}
    assert (by["KO"]["rank"], by["KO"]["grade"], by["KO"]["status"], by["KO"]["has_card"]) == (None, "mid", "watching", True)
    assert (by["2222.SR"]["ticker"], by["2222.SR"]["exchange"]) == ("2222.SR", "Tadawul")
    assert (by["Fortum"]["ticker"], by["Fortum"]["exchange"]) == (None, "Nasdaq Helsinki")
    assert (by["copper"]["ticker"], by["copper"]["exchange"], by["copper"]["rank"]) == (None, None, 1)


def test_one_ticker_two_stock_rows(db, env):
    chain_week(db)
    add_stock(db, "KO", grade="weak", status="archived")
    add_stock(db, "KO", grade="mid", status="watching")
    run.sunday(SUNDAY_NOON)
    ko = [r for r in write.read("2026-W49")["rows"] if r["key"] == "KO"][0]
    assert (ko["grade"], ko["status"]) == ("mid", "watching")
    add_stock(db, "KO", grade="solid", status="candidate")             # two rows not archived: unclear which → null
    write.path("2026-W49").unlink()
    run.sunday(SUNDAY_NOON)
    ko = [r for r in write.read("2026-W49")["rows"] if r["key"] == "KO"][0]
    assert (ko["grade"], ko["status"]) == (None, None)


# --- what may never leave ----------------------------------------------------------------------------------------------------------

def test_private_fields_never_appear(db, env):
    chain_week(db)
    add_stock(db, "KO", in_portfolio="yes")
    run.sunday(SUNDAY_NOON)
    text = (files(env) / "2026-W49.json").read_text()
    for word in ("points", "posts_30d", "in_portfolio", "holdings"):
        assert word not in text


@pytest.mark.parametrize("sql", ["SELECT * FROM holdings", "SELECT * FROM snapshots", "SELECT * FROM other_assets",
                                 "SELECT * FROM valuations", "SELECT in_portfolio FROM stocks", "SELECT points FROM counts",
                                 "SELECT posts_30d FROM counts", "SELECT full_text FROM articles"])
def test_the_export_connection_cannot_read_private_tables(db, sql):
    conn = run.connect()
    try:
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(sql).fetchall()
    finally:
        conn.close()


def test_an_unknown_field_stops_the_write(db, env):
    chain_week(db)
    conn = run.connect()
    try:
        doc = run.document(conn, pick_run(conn, "2026-W49"), final=False)
    finally:
        conn.close()
    doc["rows"][0]["points"] = 2
    with pytest.raises(allowlist.ExportError):
        write.write_week(doc)
    assert not (files(env) / "2026-W49.json").exists()


# --- writing -----------------------------------------------------------------------------------------------------------------------

def test_sunday_then_monday_final(db, env):
    add_run(db, "sunday", CHAIN_START, None, status="running")
    assert run.sunday(SUNDAY_NOON) is None and not files(env).exists()          # chain still running: silent, nothing written
    db.execute("DELETE FROM runs")
    db.commit()
    chain_week(db)
    run.sunday(SUNDAY_NOON)
    first = (files(env) / "2026-W49.json").read_text()
    run.sunday(SUNDAY_NOON)                                                       # second call: silent, file unchanged
    assert (files(env) / "2026-W49.json").read_text() == first
    run.final(MONDAY_0005)
    doc = write.read("2026-W49")
    assert doc["final"] is True and doc["run_at"] == "2026-12-06T06:00:02Z"
    index = json.loads((files(env) / "index.json").read_text())
    assert index == {"schema": 1, "sample": False, "latest": "2026-W49", "generated_at": index["generated_at"], "weeks": ["2026-W49"]}
    assert json.loads((files(env) / "latest.json").read_text()) == doc


def test_a_final_file_is_never_written_again(db, env):
    chain_week(db)
    run.final(MONDAY_0005)
    before = (files(env) / "2026-W49.json").read_text()
    add_count(db, "2026-12-06T06:00:02Z", "stock", "XOM")
    run.final(MONDAY_0005)
    run.sunday(SUNDAY_NOON)
    assert run.one("2026-W49", now=MONDAY_0005).endswith("never written again.")
    assert (files(env) / "2026-W49.json").read_text() == before
    assert not list(files(env).glob(".*.tmp"))


def test_monday_final_writes_no_run_and_index_has_no_gaps(db, env):
    chain_week(db)
    run.final(MONDAY_0005)
    run.final(datetime(2026, 12, 20, 21, 5, tzinfo=UTC))              # W51 ended with no run at all
    assert write.read("2026-W51")["status"] == "no_run"
    assert write.read("2026-W51")["run_at"] is None
    index = json.loads((files(env) / "index.json").read_text())
    assert index["weeks"] == ["2026-W49", "2026-W50", "2026-W51"] and index["latest"] == "2026-W51"


def test_backfill(db, env):
    sid = add_stock(db, "KO", grade="solid")
    db.execute("INSERT INTO card_entries (stock_id, date, record, who, grade, created_at) VALUES (?, '2026-11-20', 'fundamental', 'agent_3', 'mid', 'x')", (sid,))
    db.execute("INSERT INTO card_entries (stock_id, date, record, who, grade, created_at) VALUES (?, '2026-12-01', 'fundamental', 'agent_3', 'solid', 'x')", (sid,))
    db.commit()
    add_run(db, "counter", "2026-11-22T06:00:00Z", "2026-11-22T06:00:02Z")      # W47
    add_count(db, "2026-11-22T06:00:01Z", "stock", "KO", rank=None, card=1)
    chain_week(db)                                                                # W49; W48 has no run
    preview = run.backfill(dry=True, now=MONDAY_0005)
    assert "dry run" in preview and not files(env).exists()
    run.backfill(now=MONDAY_0005)
    w47, w48, w49 = write.read("2026-W47"), write.read("2026-W48"), write.read("2026-W49")
    assert all(d["backfilled"] and d["final"] for d in (w47, w48, w49))
    assert w48["status"] == "no_run"
    assert (w47["rows"][0]["grade"], w47["rows"][0]["status"]) == ("mid", None)  # the grade at that week's end, no status history
    assert [r["grade"] for r in w49["rows"] if r["key"] == "KO"] == ["solid"]
    assert run.backfill(now=MONDAY_0005).endswith("already has its file.")     # a second backfill touches nothing


def test_sources_follow_skip_sites(monkeypatch):
    from shared import config
    real = config.settings
    monkeypatch.setattr(config, "settings", lambda: {**real(), "eye": {"skip_sites": []}})
    assert run.sources() == ["emtia", "dragonomi"]


def test_cli(db, env, capsys):
    assert cli.main(["--bogus"]) == 2
    assert cli.main(["--week", "2026-W49", "--dry"]) == 0
    assert "dry run" in capsys.readouterr().out
    assert db.execute("SELECT status FROM runs WHERE job = 'export' ORDER BY id DESC").fetchone()[0] == "ok"
    assert drive.export_dir() == env["drive"] / "Export" / "candidates"
