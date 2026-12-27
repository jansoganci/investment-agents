"""P1.1: what a pass left incomplete is taken up again, a few times, without rewriting what was recorded."""

from __future__ import annotations

import json

import pytest

from agents.eye import companies, inbox, recovery, report, run, scanlog, tags
from shared import ai, clock, config
from shared import db as dbmod
from shared.db import migrations

from .helpers import DRAGONOMI_FULL, DRAGONOMI_TEASER, EMTIA_FULL, EMTIA_GATED, page
from .test_report import at, day_block, day_counts, listing, local, started, u, web  # noqa: F401  (fixtures and helpers)
from .test_run import DR, EM, go
from .test_scanlog import LINE, ai_pass, companies_on, model

EMPTY_PAGE = page('<article class="ghost-content"></article>')
GLOSSARY_PAGE = page('<article class="ghost-content"><p>x</p></article>', tags=("Emtia Sözlüğü",))


def q(db, sql, *args):
    return db.execute(sql, args).fetchall()


def tried(db, stage):
    return q(db, "SELECT attempt, status, reason FROM eye_recovery WHERE stage = ? ORDER BY id", stage)


def requests(web, name):
    return sum(url == u(name) for url, _ in web.calls)


def article(db, name, column):
    return q(db, f"SELECT {column} FROM articles WHERE url = ?", u(name))[0][0]


def inbox_text(env):
    return "".join(p.read_text(encoding="utf-8") for p in sorted((env["drive"] / "Inbox").glob("*.md")))


def recovery_settings(monkeypatch, **values):
    real = config.settings
    monkeypatch.setattr(config, "settings", lambda: {**real(), "eye": {**real()["eye"], "recovery": values}})


def cut_article(db, web, at):
    """26 December, 07:00: one post, cut by the paywall."""
    listing(web, "a")
    web.pages[u("a")] = EMTIA_GATED
    at("2026-12-26 07:00")
    go(db, web)


def next_day(db, web, at, day, **kw):
    """A pass on that day that also reads one new full post: the evidence that the login works."""
    listing(web, "a", *[f"n{d}" for d in range(27, day + 1)])
    at(f"2026-12-{day} 07:00")
    return go(db, web, **kw)


# --- cut articles ---------------------------------------------------------------------------------------------------------

def test_a_cut_article_is_read_again_only_after_the_site_gives_a_full_page(db, env, started, at, monkeypatch):
    model(monkeypatch)
    listing(started, "a")
    started.pages[u("a")] = EMTIA_GATED
    at("2026-12-26 07:00")
    ai_pass(db, started)
    cut_text = article(db, "a", "full_text")
    at("2026-12-26 13:00")
    ai_pass(db, started)
    assert requests(started, "a") == 1                           # nothing shows the login works: not asked

    started.pages[u("a")] = EMTIA_FULL                           # the cookie is renewed; a new post comes in full
    listing(started, "a", "b")
    at("2026-12-26 20:00")
    result = ai_pass(db, started)

    assert result.recovered == 1 and requests(started, "a") == 2 and result.message() is None
    assert article(db, "a", "text_missing") == 0 and "Soya fasulyesi" in article(db, "a", "full_text")
    assert article(db, "a", "sentence") == LINE
    assert q(db, "SELECT full_text, text_missing FROM eye_originals") == [(cut_text, 1)]          # the first evidence is kept
    assert q(db, "SELECT result FROM eye_items i JOIN eye_urls x ON x.id = i.url_id WHERE x.safe_url = ?", u("a")) == [("text_missing",)]
    assert tried(db, "text") == [(1, "started", None), (1, "succeeded", None)]
    assert inbox_text(env).count(f"({u('a')})") == 1 and inbox_text(env).count(f"({u('b')})") == 1

    at("2026-12-27 07:00")
    ai_pass(db, started)
    assert requests(started, "a") == 2 and inbox_text(env).count(f"({u('a')})") == 1              # once, and never again


def test_a_recovery_is_added_beside_the_day_it_never_rewrites_it(db, started, at):
    cut_article(db, started, at)
    before = day_counts(db, "2026-12-26")
    started.pages[u("a")] = EMTIA_FULL
    next_day(db, started, at, 27)
    after = day_counts(db, "2026-12-26")
    assert dict(after["outstanding"]) == dict(before["outstanding"]) == {"text_missing": 1}
    assert after["collected"] == before["collected"] == 0 and (before["later_collected"], after["later_collected"]) == (0, 1)
    assert after["unexplained"] == 0
    text = report.build(db, "week")
    assert "Since then: 1 collected, 0 closed without collection, 0 still outstanding." in day_block(text, "2026-12-26")
    assert "Cut or empty articles: recovered 1" in text and "Stored without their text" not in text
    assert report.open_addresses(db)[1] == []


def test_a_page_that_stays_cut_is_asked_three_more_times_then_left(db, started, at):
    cut_article(db, started, at)
    gave_up, messages = [], []
    for day in range(27, 32):
        result = next_day(db, started, at, day)
        gave_up.append(result.gave_up)
        messages.append(result.message() or "")
    assert requests(started, "a") == 4                                       # the first read and three retries
    assert gave_up == [{}, {}, {"text": 1}, {}, {}]
    assert "Retries used up, not tried again: 1 (text 1)." in messages[2] and "Retries used up" not in "".join(messages[3:])
    assert tried(db, "text")[-2:] == [(3, "failed", "still_cut"), (3, "exhausted", "still_cut")]
    text = report.build(db, "week")
    assert "cut, article #1 · gave up after 3 retries" in text
    assert "Given up on, any age (1); not tried again:\n  - text: article #1 — the page is still cut" in text
    assert article(db, "a", "text_missing") == 1 and q(db, "SELECT count(*) FROM eye_originals") == [(0,)]


def test_two_retries_of_one_article_are_hours_apart(db, started, at):
    cut_article(db, started, at)
    next_day(db, started, at, 27)                                             # retry 1 at 07:00
    listing(started, "a", "n27", "later")
    at("2026-12-27 13:00")
    go(db, started)                                                           # a new full page, but too soon
    assert requests(started, "a") == 2
    next_day(db, started, at, 28)
    assert requests(started, "a") == 3


def test_without_a_new_full_page_a_failed_retry_is_not_repeated(db, started, at):
    cut_article(db, started, at)
    next_day(db, started, at, 27)
    for day in (28, 29, 30):                                                  # the cookie has expired: nothing new is full
        at(f"2026-12-{day} 07:00")
        go(db, started)
    assert requests(started, "a") == 2 and recovery.used(recovery.rows_of(db, "text", 1)) == 1
    assert "1 of 3 retries used; waits for the site to give a full page" in report.build(db, "week")


def test_one_cut_answer_ends_that_sites_turn_for_the_pass(db, started, at):
    listing(started, "a", "b")
    started.pages[u("a")] = started.pages[u("b")] = EMTIA_GATED
    at("2026-12-26 07:00")
    go(db, started)
    listing(started, "a", "b", "n")
    at("2026-12-27 07:00")
    go(db, started)
    assert requests(started, "a") + requests(started, "b") == 3               # one of the two was asked again, not both


# --- a paywall answer locks the whole site until a newer full page -----------------------------------------------------------

def passes_on(db, web, at, *days):
    for day in days:
        at(f"2026-12-{day} 12:00")
        go(db, web)


def test_an_empty_article_that_meets_the_paywall_waits_like_a_cut_one(db, started, at):
    listing(started, "a")
    started.pages[u("a")] = EMPTY_PAGE
    at("2026-12-26 07:00")
    go(db, started)
    started.pages[u("a")] = EMTIA_GATED
    passes_on(db, started, at, 27)
    assert requests(started, "a") == 2 and tried(db, "text")[-1] == (1, "failed", "still_cut")
    passes_on(db, started, at, 28, 29, 30)                                        # nothing says the login works again
    assert requests(started, "a") == 2 and recovery.used(recovery.rows_of(db, "text", 1)) == 1
    assert "1 of 3 retries used; waits for the site to give a full page" in report.build(db, "week")

    started.pages[u("a")] = EMTIA_FULL
    listing(started, "a", "n")
    passes_on(db, started, at, 31)
    assert requests(started, "a") == 3
    assert "Soya fasulyesi" in article(db, "a", "full_text")


def test_one_paywall_answer_holds_back_the_sites_other_cut_articles(db, started, at):
    listing(started, "a", "b")
    started.pages[u("a")] = started.pages[u("b")] = EMTIA_GATED
    at("2026-12-26 07:00")
    go(db, started)
    listing(started, "a", "b", "n")
    passes_on(db, started, at, 27)                                                # a full page, then one of the two is still cut
    assert requests(started, "a") + requests(started, "b") == 3
    passes_on(db, started, at, 28, 29, 30)                                        # the other must not be tried on the old evidence
    assert requests(started, "a") + requests(started, "b") == 3
    assert sum(recovery.used(recovery.rows_of(db, "text", i)) for i in (1, 2)) == 1

    started.pages[u("a")] = started.pages[u("b")] = EMTIA_FULL               # the login is renewed: a new post comes in full
    listing(started, "a", "b", "n", "m")
    passes_on(db, started, at, 31)
    assert article(db, "a", "text_missing") == 0 and article(db, "b", "text_missing") == 0


def test_a_newly_cut_post_holds_back_recovery_too(db, started, at):
    listing(started, "a")
    started.pages[u("a")] = EMPTY_PAGE
    at("2026-12-26 07:00")
    go(db, started)
    listing(started, "a", "locked")
    started.pages[u("locked")] = EMTIA_GATED                                  # the login has expired: a new post comes cut
    passes_on(db, started, at, 27, 28)
    assert requests(started, "a") == 1 and requests(started, "locked") == 1 and tried(db, "text") == []

    started.pages[u("a")] = started.pages[u("locked")] = EMTIA_FULL
    listing(started, "a", "locked", "n")
    passes_on(db, started, at, 29)
    assert requests(started, "a") == 2 and requests(started, "locked") == 2
    assert article(db, "locked", "text_missing") == 0 and "Soya fasulyesi" in article(db, "a", "full_text")


@pytest.mark.parametrize("locked, open_", [(EM, DR), (DR, EM)], ids=["emtia locked", "dragonomi locked"])
def test_one_sites_paywall_does_not_hold_back_the_other(db, started, at, locked, open_):
    gated = {EM: EMTIA_GATED, DR: DRAGONOMI_TEASER}
    full = {EM: EMTIA_FULL, DR: DRAGONOMI_FULL}
    names = {EM: ["old-1"], DR: ["old-3"]}

    def publish(site, name, answer):
        names[site].append(name)
        started.set_sitemap(site, names[site])
        started.pages[u(name, site)] = answer

    def asked(site, name):
        return sum(url == u(name, site) for url, _ in started.calls)

    for site in (locked, open_):
        publish(site, "cut", gated[site])
    at("2026-12-26 07:00")
    go(db, started)
    publish(open_, "new", full[open_])                                        # only one site shows a full page
    started.pages[u("cut", open_)] = full[open_]
    passes_on(db, started, at, 27)
    assert asked(open_, "cut") == 2 and asked(locked, "cut") == 1

    publish(locked, "new", full[locked])
    started.pages[u("cut", locked)] = full[locked]
    passes_on(db, started, at, 28)
    assert asked(locked, "cut") == 2
    assert q(db, "SELECT count(*) FROM articles WHERE text_missing = 1") == [(0,)]


@pytest.mark.parametrize("answer, how", [(404, "gone"), (GLOSSARY_PAGE, "glossary")])
def test_a_page_that_is_gone_or_glossary_is_closed_at_once(db, started, at, answer, how):
    cut_article(db, started, at)
    started.pages[u("a")] = answer
    for day in (27, 28, 29):
        next_day(db, started, at, day)
    assert requests(started, "a") == 2 and tried(db, "text") == [(1, "started", None), (1, "closed", how)]
    first = day_counts(db, "2026-12-26")
    assert (first["later_collected"], dict(first["later_closed"])) == (0, {how: 1})


def test_an_empty_article_is_read_again_and_given_up_if_it_stays_empty(db, started, at):
    listing(started, "a", "b")
    started.pages[u("a")] = started.pages[u("b")] = EMPTY_PAGE
    at("2026-12-26 07:00")
    go(db, started)
    started.pages[u("b")] = EMTIA_FULL
    for day in range(27, 32):                                                 # no new post is needed for an empty page
        at(f"2026-12-{day} 07:00")
        go(db, started)
    assert requests(started, "b") == 2 and article(db, "b", "full_text") != ""
    assert requests(started, "a") == 4
    assert tried(db, "text")[-1] == (3, "exhausted", "still_empty")


def test_new_posts_come_first_within_the_page_limit(db, started, at):
    cut_article(db, started, at)
    listing(started, "a", "b", "c")
    at("2026-12-27 07:00")
    go(db, started, cap=2)
    assert requests(started, "a") == 1                                        # the limit went to the new posts
    listing(started, "a", "b", "c", "d")
    at("2026-12-28 07:00")
    go(db, started, cap=2)
    assert requests(started, "a") == 2


def test_a_block_while_reading_again_stops_the_pass_and_counts_the_try(db, started, at, monkeypatch):
    from agents.eye import http
    model(monkeypatch)
    cut_article(db, started, at)
    started.pages[u("a")] = http.Blocked("429")
    listing(started, "a", "n")
    at("2026-12-27 07:00")
    with pytest.raises(run.PassStopped) as stopped:
        ai_pass(db, started)
    assert stopped.value.reason == "blocked"
    assert tried(db, "text") == [(1, "started", None), (1, "failed", "blocked")]
    assert article(db, "n", "text_missing") == 0 and article(db, "n", "sentence") is None        # saved; its summary comes next pass
    assert q(db, "SELECT outcome FROM eye_scans WHERE site = 'emtia' ORDER BY id DESC LIMIT 1") == [("complete",)]


def test_a_restore_that_fails_half_way_changes_nothing_but_the_count(db, started, at, monkeypatch):
    cut_article(db, started, at)
    before = q(db, "SELECT * FROM articles")
    started.pages[u("a")] = EMTIA_FULL
    listing(started, "a", "n")
    at("2026-12-27 07:00")

    real = scanlog.processing

    def broken(conn, run_id, stage, status, **kw):
        if status == "pending" and kw.get("article_id") == 1:
            raise RuntimeError("disk")
        real(conn, run_id, stage, status, **kw)

    monkeypatch.setattr(recovery.scanlog, "processing", broken)
    with pytest.raises(RuntimeError):
        go(db, started)
    db.rollback()                                                             # what closing the connection does
    assert q(db, "SELECT * FROM articles WHERE id = 1") == before
    assert q(db, "SELECT count(*) FROM eye_originals") == [(0,)] and tried(db, "text") == [(1, "started", None)]


def test_a_retry_that_kills_the_pass_is_counted_and_ends(db, started, at):
    listing(started, "a")
    started.pages[u("a")] = EMPTY_PAGE
    at("2026-12-26 07:00")
    go(db, started)
    started.pages[u("a")] = RuntimeError("killed")
    for day in (27, 28, 29):
        at(f"2026-12-{day} 07:00")
        with pytest.raises(RuntimeError):
            go(db, started)
    at("2026-12-30 07:00")
    result = go(db, started)
    assert requests(started, "a") == 4 and result.gave_up == {"text": 1}
    assert tried(db, "text")[-1] == (3, "exhausted", "interrupted")


def test_two_processes_cannot_claim_the_same_try(db, env, at):
    db.execute("INSERT INTO articles (url, site, title, created_at) VALUES ('https://x.invalid/a', 'emtia', 't', 'x')")
    db.commit()
    other = dbmod.connect()
    try:
        first, second = recovery.Book(db), recovery.Book(other)
        assert second.due("summary", [1]) == [1]                             # both saw it due …
        assert first.claim("summary", 1) == 1
        assert second.claim("summary", 1) is None                            # … only one gets the try
    finally:
        other.close()


def test_work_a_recently_killed_pass_had_in_hand_is_left_until_it_can_be_told_apart(db, started, at, monkeypatch):
    model(monkeypatch)
    one_full_post(db, started, at)
    go(db, started)                                                           # saved, its summary still to write
    db.execute("INSERT INTO runs (job, started_at, status) VALUES ('eye', ?, 'running')", (clock.utc_iso(),))
    killed = db.execute("SELECT max(id) FROM runs").fetchone()[0]
    scanlog.processing(db, killed, "summary", "started", article_id=1)
    fake = model(monkeypatch)
    at("2026-12-26 08:00")                                                    # run again by hand an hour later
    ai_pass(db, started)
    assert not [c for c in fake.calls if c[1].startswith("You summarise")]
    later(db, started, at, 27)                                                # the killed run is over: one counted retry
    assert article(db, "a", "sentence") == LINE and tried(db, "summary") == [(1, "started", None), (1, "succeeded", None)]


# --- what was recorded before is left alone --------------------------------------------------------------------------------

def test_older_records_that_say_nothing_are_never_taken_up(db, started, at, monkeypatch):
    companies_on(monkeypatch)
    db.execute("INSERT INTO articles (url, site, title, full_text, text_missing, created_at)"
               " VALUES (?, 'emtia', 'old cut', 'half', 1, '2026-10-01T00:00:00Z')", (u("cut"),))
    db.execute("INSERT INTO articles (url, site, title, full_text, sentence, companies, text_missing, created_at)"
               " VALUES (?, 'emtia', 'old', 'words', '', '[]', 0, '2026-10-01T00:00:00Z')", (u("old"),))
    db.commit()
    fake = model(monkeypatch)
    for day in (26, 27):
        listing(started, f"n{day}")
        at(f"2026-12-{day} 07:00")
        ai_pass(db, started)
    assert requests(started, "cut") == 0 and article(db, "old", "sentence") == "" and article(db, "old", "companies") == "[]"
    assert not [c for c in fake.calls if "words" in c[2]] and tried(db, "text") == []


def test_retrying_can_be_switched_off(db, started, at, monkeypatch):
    recovery_settings(monkeypatch, max_attempts=0)
    cut_article(db, started, at)
    started.pages[u("a")] = EMTIA_FULL
    next_day(db, started, at, 27)
    assert requests(started, "a") == 1 and q(db, "SELECT count(*) FROM eye_recovery") == [(0,)]
    assert "retrying is switched off" in report.build(db, "week")


# --- summaries ------------------------------------------------------------------------------------------------------------

def one_full_post(db, web, at, day=26):
    listing(web, "a")
    at(f"2026-12-{day} 07:00")


def later(db, web, at, day):
    at(f"2026-12-{day} 07:00")
    return ai_pass(db, web)


def test_a_summary_that_failed_is_retried_and_delivered_once(db, env, started, at, monkeypatch):
    model(monkeypatch, line="")
    one_full_post(db, started, at)
    ai_pass(db, started)
    model(monkeypatch)
    later(db, started, at, 27)
    later(db, started, at, 28)
    assert article(db, "a", "sentence") == LINE and tried(db, "summary") == [(1, "started", None), (1, "succeeded", None)]
    assert inbox_text(env).count(f"({u('a')})") == 1
    assert "Summaries: recovered 1" in report.build(db, "week")
    assert q(db, "SELECT reason FROM eye_processing WHERE stage = 'summary' AND status = 'failed'") == [("unusable_answer",)]  # kept


def test_a_summary_that_never_works_is_given_up(db, started, at, monkeypatch):
    fake = model(monkeypatch, line="")
    one_full_post(db, started, at)
    results = [ai_pass(db, started)] + [later(db, started, at, day) for day in (27, 28, 29, 30, 31)]
    assert len([c for c in fake.calls if c[1].startswith("You summarise")]) == 8                 # four tries, two asks each
    assert [r.gave_up for r in results] == [{}, {}, {}, {"summary": 1}, {}, {}]
    assert q(db, "SELECT will_retry FROM eye_processing WHERE stage = 'summary' AND status = 'failed' ORDER BY id") == [(1,), (1,), (1,), (0,)]
    assert "summary: article #1 — the answer could not be used" in report.build(db, "week")


def test_a_model_outage_is_bounded_and_ends_when_the_model_is_back(db, env, started, at, monkeypatch):
    def down(*args, **kwargs):
        raise ai.AIError("down", outcomes=("refused",))

    real = ai.call
    monkeypatch.setattr(ai, "call", down)
    listing(started, "a", "b")
    at("2026-12-26 07:00")
    ai_pass(db, started)
    monkeypatch.setattr(ai, "call", real)
    at("2026-12-27 07:00")
    model(monkeypatch)
    ai_pass(db, started)
    assert inbox_text(env).count(f"({u('a')})") == 1 and inbox_text(env).count(f"({u('b')})") == 1


def test_the_monthly_limit_uses_up_no_try_and_sends_nothing(db, started, at, monkeypatch):
    model(monkeypatch, line="")
    one_full_post(db, started, at)
    ai_pass(db, started)
    db.execute("INSERT INTO ai_calls (job, provider, model, cost_usd, estimated, outcome, created_at)"
               " VALUES ('strong', 'x', 'x', 1000, 0, 'ok', ?)", (clock.utc_iso(local("2026-12-26 08:00")),))
    db.commit()
    fake = model(monkeypatch)
    for day in (27, 28, 29, 30):
        later(db, started, at, day)
    assert fake.calls == [] and recovery.used(recovery.rows_of(db, "summary", 1)) == 0
    assert tried(db, "summary")[-1] == (1, "not_sent", "nothing_sent")
    at("2027-01-02 07:00")                                                    # a new month
    ai_pass(db, started)
    assert article(db, "a", "sentence") == LINE


def test_only_so_many_are_retried_in_one_pass_and_new_posts_go_first(db, started, at, monkeypatch):
    recovery_settings(monkeypatch, per_pass=2)
    model(monkeypatch, line="")
    listing(started, "a", "b", "c")
    at("2026-12-26 07:00")
    ai_pass(db, started)
    fake = model(monkeypatch)
    listing(started, "a", "b", "c", "new")
    started.pages[u("new")] = page('<article class="ghost-content"><p>Brand new words.</p></article>')
    later(db, started, at, 27)
    asked = [c[2] for c in fake.calls if c[1].startswith("You summarise")]
    assert len(asked) == 3 and "Brand new words." in asked[0]


# --- companies ------------------------------------------------------------------------------------------------------------

def test_a_company_extraction_that_failed_is_retried_a_few_times(db, started, at, monkeypatch):
    companies_on(monkeypatch)
    fake = model(monkeypatch, names="not a list")
    one_full_post(db, started, at)
    ai_pass(db, started)
    for day in (27, 28, 29, 30, 31):
        later(db, started, at, day)
    assert len([c for c in fake.calls if c[1] == companies.SYSTEM]) == 8
    assert article(db, "a", "companies") is None and tried(db, "companies")[-1] == (3, "exhausted", "unusable_answer")


def test_no_company_found_is_an_answer_not_a_failure(db, started, at, monkeypatch):
    companies_on(monkeypatch)
    fake = model(monkeypatch, names=())
    one_full_post(db, started, at)
    ai_pass(db, started)
    later(db, started, at, 27)
    assert len([c for c in fake.calls if c[1] == companies.SYSTEM]) == 1 and article(db, "a", "companies") == "[]"
    assert tried(db, "companies") == []


def test_an_empty_list_stored_after_every_model_was_cut_is_asked_again(db, started, at, monkeypatch):
    """What an earlier version wrote: '[]' with a record that says every model cut its answer."""
    companies_on(monkeypatch)
    model(monkeypatch, names=())
    one_full_post(db, started, at)
    ai_pass(db, started)
    db.execute("INSERT INTO eye_processing (stage, article_id, status, reason, will_retry, created_at)"
               " VALUES ('companies', 1, 'failed', 'all_models_cut', 0, 'x')")
    db.commit()
    fake = model(monkeypatch, names=("BHP",))
    later(db, started, at, 27)
    assert len([c for c in fake.calls if c[1] == companies.SYSTEM]) == 1 and tried(db, "companies")[-1] == (1, "succeeded", None)


# --- tags -----------------------------------------------------------------------------------------------------------------

def leaves_out(name):
    return lambda asked: [{"tag": t, "kind": "other"} for t in asked if t != name]


def test_a_name_the_model_leaves_out_is_asked_alone_then_given_up(db, started, at, monkeypatch):
    fake = model(monkeypatch, tag_answer=leaves_out("Asya"))
    one_full_post(db, started, at)
    ai_pass(db, started)
    for day in (27, 28, 29, 30, 31):
        later(db, started, at, day)
    asked = [c[2] for c in fake.calls if "TAGS:\n" in c[2]]
    names = [[d["tag"] for d in json.loads(prompt.split("TAGS:\n")[1].split("\n\nYour previous")[0])] for prompt in asked]
    assert names[0] == ["Petrol", "Asya"] and names[1:] == [["Asya"]] * 6
    assert tried(db, "tags")[-1] == (3, "exhausted", "unusable_answer")
    assert "tags: tag 'Asya' — the answer could not be used" in report.build(db, "week")

    model(monkeypatch)                                                        # the command run by hand is not bound by the count
    tags.classify_new(db, None, seclist=tags.SecList(lambda: []))
    assert q(db, "SELECT count(*) FROM tags WHERE tag = 'Asya'") == [(1,)]
    assert "Given up on" not in report.build(db, "week")


# --- Inbox ----------------------------------------------------------------------------------------------------------------

def broken_inbox(monkeypatch, *, after_writing=False, error=OSError("no drive")):
    real = inbox.append

    def append(items):
        if not items:
            return None
        if after_writing:
            real(items)
        raise error

    monkeypatch.setattr(run.inbox, "append", append)
    return lambda: monkeypatch.setattr(run.inbox, "append", real)


def test_a_line_that_could_not_be_written_is_delivered_once_later(db, env, started, at, monkeypatch):
    model(monkeypatch)
    one_full_post(db, started, at)
    repair = broken_inbox(monkeypatch)
    with pytest.raises(OSError):
        ai_pass(db, started)
    repair()
    later(db, started, at, 27)
    later(db, started, at, 28)
    assert inbox_text(env).count(f"({u('a')})") == 1 and tried(db, "inbox") == [(1, "started", None), (1, "succeeded", None)]


@pytest.mark.parametrize("after_writing", [True, False], ids=["died after writing", "died before writing"])
def test_an_interrupted_delivery_ends_with_exactly_one_line(db, env, started, at, monkeypatch, after_writing):
    model(monkeypatch)
    one_full_post(db, started, at)
    repair = broken_inbox(monkeypatch, after_writing=after_writing, error=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        ai_pass(db, started)
    repair()
    later(db, started, at, 27)
    later(db, started, at, 28)
    assert inbox_text(env).count(f"({u('a')})") == 1
    assert q(db, "SELECT status FROM eye_processing WHERE stage = 'inbox' AND article_id = 1 ORDER BY id DESC LIMIT 1") == [("succeeded",)]


def test_a_line_already_in_the_file_is_not_written_again(db, env, started, at, monkeypatch):
    model(monkeypatch)
    one_full_post(db, started, at)
    repair = broken_inbox(monkeypatch, after_writing=True)
    with pytest.raises(OSError):
        ai_pass(db, started)
    repair()
    later(db, started, at, 27)
    assert inbox_text(env).count(f"({u('a')})") == 1 and tried(db, "inbox") == [(0, "succeeded", "already_in_file")]


def test_an_inbox_that_stays_broken_is_given_up_after_three_retries(db, env, started, at, monkeypatch):
    model(monkeypatch)
    one_full_post(db, started, at)
    broken_inbox(monkeypatch)
    for day in (26, 27, 28, 29):
        at(f"2026-12-{day} 07:00")
        with pytest.raises(OSError):
            ai_pass(db, started)
    later(db, started, at, 30)                                                # nothing left to write: the pass is fine again
    assert tried(db, "inbox")[-1] == (3, "exhausted", "write_error")


# --- the database ---------------------------------------------------------------------------------------------------------

def test_step_21_adds_two_tables_and_keeps_their_rows(env):
    env["data"].mkdir(parents=True)
    conn = dbmod._open(env["data"] / "old.sqlite")
    try:
        dbmod.upgrade(conn, [(n, sql) for n, sql in migrations.STEPS if n <= 20])
        conn.execute("INSERT INTO articles (url, site, title, created_at) VALUES ('https://x.invalid/a', 'emtia', 't',"
                     " '2026-12-26T04:00:00Z')")
        conn.commit()
        assert "Retries" not in report.build(conn, "week")                    # the report on a database not yet upgraded
        before = {name: conn.execute(f"SELECT * FROM {name}").fetchall() for name in dbmod.tables(conn)}
        assert dbmod.upgrade(conn, [(n, sql) for n, sql in migrations.STEPS if n <= 21]) == [21]      # step 21 alone
        assert all(conn.execute(f"SELECT * FROM {name}").fetchall() == rows for name, rows in before.items())
        assert set(dbmod.tables(conn)) - set(before) == {"eye_originals", "eye_recovery"}
        conn.execute("INSERT INTO eye_originals (article_id, text_missing, saved_at) VALUES (1, 1, 'x')")
        conn.execute("INSERT INTO eye_recovery (stage, article_id, attempt, status, created_at) VALUES ('text', 1, 1, 'started', 'x')")
        for statement in ("DELETE FROM eye_originals", "UPDATE eye_originals SET full_text = 'y'", "DELETE FROM eye_recovery",
                          "UPDATE eye_recovery SET status = 'failed'"):
            with pytest.raises(Exception, match="append-only"):
                conn.execute(statement)
    finally:
        conn.close()
