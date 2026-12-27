"""The report: what it says about passes, open addresses and processing, and what it refuses to guess."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from agents.eye import report, run
from shared import clock
from shared import db as dbmod
from shared.db import migrations

from .helpers import EMTIA_FULL, EMTIA_GATED
from .test_run import DR, EM, Web, first_run, go


def local(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=clock.LOCAL).astimezone(timezone.utc)


@pytest.fixture
def at(monkeypatch):
    """Set the time the program sees (Istanbul)."""
    def set_time(text):
        monkeypatch.setattr(clock, "now_utc", lambda: local(text))
    set_time("2026-12-25 07:00")
    return set_time


@pytest.fixture
def web():
    return Web()


@pytest.fixture
def started(db, web, at):
    first_run(db, web, em=("old-1",))
    return web


def u(name, site=EM):
    return f"{site.base}/{name}/"


def listing(web, *names):
    web.set_sitemap(EM, ["old-1", *names])
    for name in names:
        web.pages.setdefault(u(name), EMTIA_FULL)


def test_with_no_record_it_says_so(db):
    assert "No pass has been recorded yet." in report.build(db, "today")


def test_an_older_database_is_unknown_not_empty(env):
    env["data"].mkdir(parents=True)
    conn = dbmod._open(env["data"] / "old.sqlite")
    dbmod.upgrade(conn, [(n, sql) for n, sql in migrations.STEPS if n <= 19])
    assert "version 19" in report.build(conn, "today") and "Nothing is known" in report.build(conn, "errors")
    conn.close()


def test_unlabelled_passes_are_counted_and_the_missing_slot_stays_unknown(db, started, at):
    at("2026-12-26 07:05")
    go(db, started)
    at("2026-12-26 13:05")
    go(db, started)
    at("2026-12-26 21:00")
    text = report.build(db, "today")
    assert "2 of 3 expected passes seen; missing slot unknown." in text and "not labelled as scheduled" in text


def test_a_missing_slot_is_named_only_when_every_pass_says_its_slot(db, started, at):
    for moment, slot in (("2026-12-26 07:01", "07:00"), ("2026-12-26 20:01", "20:00")):
        at(moment)
        go(db, started, triggered_by="scheduled", slot=slot)
    at("2026-12-26 21:00")
    text = report.build(db, "today")
    assert "2 of 3 due passes seen; no pass recorded for 13:00." in text
    assert "scheduled for 07:00" in text and "Pass started 2026-12-26 07:01, finished 07:01" in text


def test_a_day_with_no_pass_at_all_is_shown_and_days_before_the_records_are_not(db, started, at):
    at("2026-12-28 23:00")
    text = report.build(db, "week")
    assert "Records begin 2026-12-25 07:00" in text and "2026-12-24" not in text.split("Records begin")[1]
    assert "\n2026-12-26\n  0 of 3 expected passes seen" not in text     # with nothing unlabelled that day, the slots are named
    assert "no pass recorded for 07:00, 13:00, 20:00" in text


def test_a_pass_across_midnight_belongs_to_the_day_of_its_slot(db, started, at):
    at("2026-12-27 00:30")
    go(db, started, triggered_by="scheduled", slot="20:00")
    at("2026-12-27 01:00")
    assert "Pass started 2026-12-27 00:30" not in report.build(db, "today")
    week = report.build(db, "week")
    assert "scheduled for 20:00" in week.split("\n2026-12-26\n")[1].split("\n2026-12-27\n")[0]


def test_a_killed_pass_is_interrupted_and_has_no_finish_time(db, started, at):
    at("2026-12-26 07:00")
    run_id = db.execute("INSERT INTO runs (job, started_at, status) VALUES ('eye', ?, 'running')", (clock.utc_iso(),)).lastrowid
    db.commit()
    from agents.eye import scanlog
    log = scanlog.ScanLog(db, {"emtia": EM, "dragonomi": DR}, run_id=run_id)
    log.start("emtia")
    at("2026-12-26 07:20")
    assert "still running" in report.build(db, "today") and "in progress" in report.build(db, "today")
    at("2026-12-26 12:00")                                    # far older than any job can run
    text = report.build(db, "today")
    assert "finish time unknown" in text and "INTERRUPTED before its sitemap was read; number of new posts unknown" in text


def test_the_source_line_reconciles_and_a_stopped_source_is_visible(db, started, at):
    listing(started, "a", "b", "c")
    started.pages[u("b")] = EMTIA_GATED
    at("2026-12-26 07:00")
    go(db, started, cap=2)
    text = report.build(db, "today")
    assert "Emtia Defteri: PARTIAL — the page limit of one pass was reached; listed 4 (4 different); seen before 1; new 3; " in text
    assert "read 1, cut by paywall 1; not processed 1 (the page limit of one pass was reached)" in text
    assert "COUNTS DO NOT ADD UP" not in text


def test_open_addresses_stay_open_until_read_and_say_when_they_left_the_sitemap(db, started, at):
    listing(started, "cut", "gone-later")
    started.pages[u("cut")] = EMTIA_GATED
    started.pages[u("gone-later")] = 500
    at("2026-12-26 07:00")
    go(db, started)
    listing(started, "cut")
    at("2026-12-26 13:00")
    go(db, started)                                    # a later quiet pass
    text = report.build(db, "today")
    assert "Not collected yet: 1 (1 failed, 0 never tried). 1 of them are no longer in the sitemap" in text
    assert "1 cut by the paywall, 0 empty body" in text and f"{u('cut')} — cut, article #1" in text


def test_a_failed_page_that_was_read_later_is_closed_in_the_errors(db, started, at):
    listing(started, "a")
    started.pages[u("a")] = 500
    at("2026-12-26 07:00")
    go(db, started)
    started.pages[u("a")] = EMTIA_FULL
    at("2026-12-26 13:00")
    go(db, started)
    errors = report.build(db, "errors")
    assert f"{u('a')} — the site answered with an error (HTTP 500); later: read" in errors
    assert "Not collected yet" not in errors


def test_processing_is_counted_by_state_and_history_without_records_is_unknown(db, started, at):
    at("2026-12-26 07:00")
    db.executemany("INSERT INTO articles (url, site, title, full_text, sentence, companies, created_at) VALUES (?, 'emtia', 't', 'x', ?, ?, ?)",
                   [("https://x.invalid/1", "A line.", '["BHP"]', clock.utc_iso()),
                    ("https://x.invalid/2", "", "[]", clock.utc_iso()),
                    ("https://x.invalid/3", None, None, clock.utc_iso())])
    db.commit()
    text = report.build(db, "today")
    assert "Summaries: succeeded 1, failed 1, unknown 1" in text
    assert "Company extraction: succeeded 1, unknown 2" in text                  # an old '[]' proves nothing
    assert "Inbox delivery: unknown 3" in text


def test_it_only_reads(db, started, at, capsys):
    listing(started, "a")
    go(db, started)
    db.commit()
    before = list(db.iterdump())
    for mode in ("today", "week", "errors"):
        assert report.main([mode]) == 0
    assert list(db.iterdump()) == before and "EYE REPORT · errors" in capsys.readouterr().out


def test_the_usage(capsys):
    assert report.main([]) == 2 and report.USAGE in capsys.readouterr().out


def test_an_address_marked_seen_without_a_record_is_unknown_not_lost(db, started, at):
    listing(started, "a")
    at("2026-12-26 07:00")
    go(db, started, cap=0)
    db.execute("INSERT INTO eye_seen (url, site, seen_at, how) VALUES (?, 'emtia', ?, 'read')", (u("a"), clock.utc_iso()))
    db.commit()                                                          # as the program before the records would have done
    text = report.build(db, "today")
    assert "1 address(es) were marked as seen later without a record of how" in text and "Not collected yet" not in text
