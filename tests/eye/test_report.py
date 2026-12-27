"""The report: what it says about passes, open addresses and processing, and what it refuses to guess."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from agents.eye import report, run
from shared import clock
from shared import db as dbmod
from shared.db import migrations

from .helpers import DRAGONOMI_FULL, EMTIA_FULL, EMTIA_GATED, page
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


def day_block(text, day):
    return text.split(f"\n{day}\n")[1].split("\n\n")[0]


def test_unlabelled_passes_never_count_as_scheduled_coverage(db, started, at):
    for moment in ("2026-12-26 07:05", "2026-12-26 13:05", "2026-12-26 20:05"):      # three of them, at the three slot times
        at(moment)
        go(db, started)
    at("2026-12-26 21:00")
    text = report.build(db, "today")
    block = day_block(text, "2026-12-26")
    assert "Confirmed scheduled passes: 0 of 3 due slots." in block
    assert "Unlabelled passes: 3 (not counted as scheduled coverage)." in block
    assert "Unknown coverage: 07:00, 13:00, 20:00." in block
    assert "expected passes seen" not in text and "No pass recorded" not in block and "not labelled as scheduled" in block


def test_confirmed_unlabelled_and_unknown_are_reported_separately(db, started, at):
    at("2026-12-26 07:01")
    go(db, started, triggered_by="scheduled", slot="07:00")
    at("2026-12-26 13:01")
    go(db, started)
    at("2026-12-26 21:00")
    block = day_block(report.build(db, "today"), "2026-12-26")
    assert "Confirmed scheduled passes: 1 of 3 due slots (07:00)." in block
    assert "Unlabelled passes: 1 (not counted" in block and "Unknown coverage: 13:00, 20:00." in block


def test_a_slot_is_named_as_missing_only_when_no_pass_could_have_been_it(db, started, at):
    for moment, slot in (("2026-12-26 07:01", "07:00"), ("2026-12-26 20:01", "20:00")):
        at(moment)
        go(db, started, triggered_by="scheduled", slot=slot)
    at("2026-12-26 21:00")
    text = report.build(db, "today")
    block = day_block(text, "2026-12-26")
    assert "Confirmed scheduled passes: 2 of 3 due slots (07:00, 20:00)." in block and "Unlabelled passes: 0." in block
    assert "No pass recorded for: 13:00." in block and "Unknown coverage" not in block
    assert "scheduled for 07:00" in text and "Pass started 2026-12-26 07:01, finished 07:01" in text


def test_every_slot_confirmed_leaves_nothing_unknown(db, started, at):
    for slot in ("07:00", "13:00", "20:00"):
        at(f"2026-12-26 {slot}")
        go(db, started, triggered_by="scheduled", slot=slot)
    at("2026-12-26 21:00")
    block = day_block(report.build(db, "today"), "2026-12-26")
    assert "3 of 3 due slots (07:00, 13:00, 20:00)." in block and "Unknown coverage: none." in block


def test_an_unlabelled_pass_after_midnight_leaves_the_evening_slot_unknown(db, started, at):
    for slot in ("07:00", "13:00"):
        at(f"2026-12-26 {slot}")
        go(db, started, triggered_by="scheduled", slot=slot)
    at("2026-12-27 00:30")
    go(db, started)
    at("2026-12-27 01:00")
    block = day_block(report.build(db, "week"), "2026-12-26")
    assert "Unknown coverage: 20:00." in block and "No pass recorded" not in block


def test_a_scheduled_pass_too_late_to_date_is_not_coverage(db, started, at):
    at("2026-12-26 15:00")                                             # 8 hours after its slot
    go(db, started, triggered_by="scheduled", slot="07:00")
    at("2026-12-26 16:00")
    block = day_block(report.build(db, "today"), "2026-12-26")
    assert "Confirmed scheduled passes: 0 of 2 due slots." in block
    assert "cannot be matched to a slot of this day: 1." in block and "Unknown coverage: 07:00, 13:00." in block


def test_a_day_with_no_pass_at_all_is_shown_and_days_before_the_records_are_not(db, started, at):
    at("2026-12-28 23:00")
    text = report.build(db, "week")
    assert "Records begin 2026-12-25 07:00" in text and "2026-12-24" not in text.split("Records begin")[1]
    assert "No pass recorded for: 07:00, 13:00, 20:00." in day_block(text, "2026-12-26")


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
    assert f"{u('a')} — the site answered with an error (HTTP 500); later: collected" in errors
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


# --- the day's new addresses, each counted once ----------------------------------------------------------------------------

def day_counts(db, day, site="emtia"):
    return report.reconcile(db, report.scans_between(db, day, day), report.seen_keys(db))[site]


def assert_adds_up(f):
    assert f["distinct"] == f["collected"] + sum(f["outstanding"].values()) + sum(f["final"].values()) + f["unrecorded"]


def test_failed_in_the_morning_and_collected_at_noon_is_one_address(db, started, at):
    listing(started, "a")
    started.pages[u("a")] = 500
    at("2026-12-26 07:00")
    go(db, started)
    started.pages[u("a")] = EMTIA_FULL
    at("2026-12-26 13:00")
    go(db, started)
    at("2026-12-26 20:00")
    go(db, started)                                                      # read already: not new any more
    f = day_counts(db, "2026-12-26")
    assert (f["distinct"], f["occurrences"], f["attempts"], f["collected"]) == (1, 2, 2, 1)
    assert sum(f["outstanding"].values()) == 0 and f["outstanding"]["failed"] == 0 and f["unexplained"] == 0
    assert_adds_up(f)
    block = day_block(report.build(db, "today"), "2026-12-26")
    assert "Emtia Defteri: 1 distinct · seen as new 2 time(s) in 3 scan(s) · 2 attempt(s)" in block
    assert "collected 1 · outstanding 0 · other final 0 · unexplained 0" in block


def test_repeated_guard_trips_count_each_waiting_address_once(db, started, at):
    listing(started, *[f"n{i}" for i in range(8)])
    for moment in ("2026-12-26 07:00", "2026-12-26 13:00", "2026-12-26 20:00"):
        at(moment)
        with pytest.raises(run.PassStopped):
            go(db, started, guard=5)
    f = day_counts(db, "2026-12-26")
    assert (f["distinct"], f["occurrences"], f["attempts"], f["collected"]) == (8, 24, 0, 0)
    assert dict(f["outstanding"]) == {"never_tried": 8} and f["unexplained"] == 0
    assert_adds_up(f)


def test_every_disposition_is_counted_apart(db, started, at):
    listing(started, "cut", "empty", "full", "gloss", "gone", "server", "zz-waiting")
    started.pages.update({u("cut"): EMTIA_GATED, u("gone"): 404, u("server"): 500,
                          u("empty"): page('<article class="ghost-content"></article>'),
                          u("gloss"): page('<article class="ghost-content"><p>x</p></article>', tags=("Emtia Sözlüğü",))})
    at("2026-12-26 07:00")
    go(db, started, cap=6)
    f = day_counts(db, "2026-12-26")
    assert (f["distinct"], f["attempts"], f["collected"]) == (7, 6, 1)
    assert dict(f["outstanding"]) == {"failed": 1, "never_tried": 1, "text_missing": 1, "empty": 1}
    assert dict(f["final"]) == {"gone": 1, "glossary": 1} and f["unexplained"] == 0
    assert_adds_up(f)


def test_the_day_is_the_scans_day_across_midnight(db, started, at):
    listing(started, "a", "b")
    started.pages[u("a")] = 500
    at("2026-12-26 13:00")
    go(db, started, triggered_by="scheduled", slot="13:00", cap=1)          # 'a' fails, 'b' waits
    started.pages[u("a")] = EMTIA_FULL
    at("2026-12-27 00:30")                                              # the 20:00 pass, after midnight
    go(db, started, triggered_by="scheduled", slot="20:00", cap=1)
    f = day_counts(db, "2026-12-26")
    assert (f["distinct"], f["attempts"], f["collected"], dict(f["outstanding"])) == (2, 2, 1, {"never_tried": 1})
    assert report.scans_between(db, "2026-12-27", "2026-12-27") == []
    at("2026-12-27 07:00")
    go(db, started, triggered_by="scheduled", slot="07:00")                  # 'b' is collected the next day
    before = day_counts(db, "2026-12-26")
    assert dict(before["outstanding"]) == {"never_tried": 1} and before["resolved_later"] == 1       # yesterday is not rewritten
    after = day_counts(db, "2026-12-27")
    assert (after["distinct"], after["collected"]) == (1, 1)
    assert "Since then: 1 collected, 0 closed without collection, 0 still outstanding." in day_block(report.build(db, "week"),
                                                                                                    "2026-12-26")


def test_a_first_pass_after_midnight_is_listed_under_the_day_of_its_slot(db, web, at):
    at("2026-12-27 00:30")
    web.set_sitemap(EM, ["old-1"])
    web.set_sitemap(DR, ["old-3"])
    go(db, web, triggered_by="scheduled", slot="20:00")
    at("2026-12-27 01:00")
    assert "Confirmed scheduled passes: 1 of 1 due slots (20:00)" in day_block(report.build(db, "week"), "2026-12-26")


def test_two_sources_are_reconciled_apart_and_together(db, started, at):
    listing(started, "a", "b")
    started.set_sitemap(DR, ["old-3", "c"])
    started.pages[u("b")] = 500
    started.pages[u("c", DR)] = DRAGONOMI_FULL
    at("2026-12-26 07:00")
    go(db, started)
    at("2026-12-26 13:00")
    go(db, started)
    em, dr = day_counts(db, "2026-12-26"), day_counts(db, "2026-12-26", "dragonomi")
    assert (em["distinct"], em["occurrences"], em["attempts"], em["collected"], dict(em["outstanding"])) == (2, 3, 3, 1, {"failed": 1})
    assert (dr["distinct"], dr["occurrences"], dr["attempts"], dr["collected"]) == (1, 1, 1, 1)
    block = day_block(report.build(db, "today"), "2026-12-26")
    assert "All sources: 3 distinct · seen as new 4 time(s) in 4 scan(s) · 4 attempt(s)" in block
    assert "collected 2 · outstanding 1 (failed 1) · other final 0 · unexplained 0" in block


def test_a_source_whose_sitemap_was_not_read_is_unknown_not_zero(db, started, at):
    listing(started, "a")
    started.pages[DR.posts_sitemap] = 500
    at("2026-12-26 07:00")
    with pytest.raises(run.PassStopped):
        go(db, started)
    block = day_block(report.build(db, "today"), "2026-12-26")
    assert "Dragonomi: unknown — no scan read its sitemap." in block and "All sources (incomplete): 1 distinct" in block


def test_a_difference_that_cannot_be_explained_is_shown(db, started, at):
    listing(started, "a")
    at("2026-12-26 07:00")
    go(db, started, cap=0)
    db.execute("INSERT INTO eye_seen (url, site, seen_at, how) VALUES (?, 'emtia', ?, 'read')", (u("a"), clock.utc_iso()))
    db.commit()
    f = day_counts(db, "2026-12-26")
    assert (f["unrecorded"], f["unexplained"], sum(f["outstanding"].values())) == (1, 1, 0)
    assert "Unexplained: 1 marked seen with no record of how" in report.build(db, "today")


# --- what counts as resolved -------------------------------------------------------------------------------------------------

EMPTY_PAGE = page('<article class="ghost-content"></article>')
GLOSSARY_PAGE = page('<article class="ghost-content"><p>x</p></article>', tags=("Emtia Sözlüğü",))


def fail_then(db, web, at, answer, **second):
    """Day 1: HTTP 500. Day 2: `answer`."""
    listing(web, "a")
    web.pages[u("a")] = 500
    at("2026-12-26 07:00")
    go(db, web)
    web.pages[u("a")] = answer
    at("2026-12-27 07:00")
    go(db, web, **second)


@pytest.mark.parametrize("answer, now", [(EMTIA_GATED, "text_missing"), (EMPTY_PAGE, "empty"), (500, "failed")],
                         ids=["cut", "empty", "failed again"])
def test_a_later_attempt_without_the_text_resolves_nothing(db, started, at, answer, now):
    fail_then(db, started, at, answer)
    first, second = day_counts(db, "2026-12-26"), day_counts(db, "2026-12-27")
    assert first["resolved_later"] == 0 and dict(first["outstanding"]) == {"failed": 1}          # day 1 stays as it was
    assert dict(second["outstanding"]) == {now: 1} and second["collected"] == 0
    errors = report.build(db, "errors")
    assert "later: collected" not in errors and "still outstanding" in errors
    assert "since then" not in report.build(db, "week").lower()


def test_a_later_success_is_collection(db, started, at):
    fail_then(db, started, at, EMTIA_FULL)
    first = day_counts(db, "2026-12-26")
    assert (first["resolved_later"], first["later_collected"], sum(first["later_closed"].values())) == (1, 1, 0)
    assert dict(first["outstanding"]) == {"failed": 1} and first["collected"] == 0               # day 1 is not rewritten
    assert "Since then: 1 collected, 0 closed without collection, 0 still outstanding." in day_block(report.build(db, "week"),
                                                                                                    "2026-12-26")
    assert "(HTTP 500); later: collected" in report.build(db, "errors")


@pytest.mark.parametrize("answer, second, how", [(404, {}, "gone"), (GLOSSARY_PAGE, {}, "glossary")], ids=["gone", "glossary"])
def test_a_later_final_answer_closes_without_collecting(db, started, at, answer, second, how):
    fail_then(db, started, at, answer, **second)
    first = day_counts(db, "2026-12-26")
    assert (first["resolved_later"], first["later_collected"], dict(first["later_closed"])) == (1, 0, {how: 1})
    assert f"Since then: 0 collected, 1 closed without collection ({how} 1), 0 still outstanding." in report.build(db, "week")
    assert f"later: closed without collection ({how})" in report.build(db, "errors")
    assert report.open_addresses(db)[:2] == ([], [])


def test_skipping_by_accept_many_closes_without_collecting(db, started, at):
    listing(started, "a")
    started.pages[u("a")] = 500
    at("2026-12-26 07:00")
    go(db, started)
    names = ["a", *[f"n{i}" for i in range(6)]]
    listing(started, *names)
    started.set_sitemap(EM, ["old-1", *names], {"a": "2026-10-01T00:00:00Z"})     # the oldest, so it is the one skipped
    at("2026-12-27 07:00")
    go(db, started, guard=4, cap=1, accept_many=True)
    first = day_counts(db, "2026-12-26")
    assert (first["later_collected"], dict(first["later_closed"])) == (0, {"skipped": 1})


@pytest.mark.parametrize("results, state", [
    ([], None), (["failed"], "failed"), (["failed", "text_missing"], "text_missing"), (["failed", "empty"], "empty"),
    (["text_missing", "failed"], "failed"), (["failed", "read"], "read"), (["text_missing", "read"], "read"),
    (["read", "failed"], "read"), (["failed", "gone"], "gone"), (["failed", "glossary"], "glossary"), (["failed", "skipped"], "skipped"),
])
def test_the_one_rule_for_what_became_of_an_address(results, state):
    assert report.disposition(results) == state


def test_each_day_and_the_open_list_agree(db, started, at):
    listing(started, "cut", "empty", "full", "gone", "stays")
    for name in ("cut", "empty", "full", "gone", "stays"):
        started.pages[u(name)] = 500
    at("2026-12-26 07:00")
    with pytest.raises(run.PassStopped):
        go(db, started)                                              # three failures in a row: two were never tried
    started.pages.update({u("cut"): EMTIA_GATED, u("empty"): EMPTY_PAGE, u("full"): EMTIA_FULL, u("gone"): 404})
    at("2026-12-27 07:00")
    go(db, started)
    first = day_counts(db, "2026-12-26")
    waiting, incomplete, unrecorded = report.open_addresses(db)
    closed = first["later_collected"] + sum(first["later_closed"].values())
    assert sum(first["outstanding"].values()) - closed == len(waiting) + len(incomplete) == 3 and unrecorded == 0
    assert sorted(a["result"] for a in waiting + incomplete) == ["empty", "failed", "text_missing"]
