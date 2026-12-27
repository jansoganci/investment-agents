"""What a pass records: candidates, their exact membership per scan, items, processing states, the warning."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from agents.eye import __main__ as cli
from agents.eye import companies, run, scanlog, tags
from shared import ai, clock, config
from shared import db as dbmod
from shared.ai.fake import FakeAI
from shared.db import migrations

from .helpers import EMTIA_FULL, EMTIA_GATED, page
from .test_run import COOKIES, DR, EM, Web, first_run, go

LINE = "The post says soybean futures closed flat on Friday."
EMPTY = page('<article class="ghost-content"></article>')


def u(name, site=EM):
    return f"{site.base}/{name}/"


@pytest.fixture
def web():
    return Web()


def q(db, sql, *args):
    return db.execute(sql, args).fetchall()


def scans(db, site="emtia"):
    cursor = db.execute("SELECT * FROM eye_scans WHERE site = ? ORDER BY id", (site,))
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def seen_as_new(db, scan):
    """The exact addresses one scan saw as new, or None when that was never recorded."""
    ids = scanlog.members(db, scan["id"])
    if ids is None:
        return None
    by_id = dict(q(db, "SELECT id, safe_url FROM eye_urls"))
    return sorted(by_id[i].rstrip("/").rsplit("/", 1)[1] for i in ids)


def items(db, scan):
    return sorted((url.rstrip("/").rsplit("/", 1)[1], result, reason) for url, result, reason in q(
        db, "SELECT u.safe_url, i.result, i.reason FROM eye_items i JOIN eye_urls u ON u.id = i.url_id WHERE i.scan_id = ?", scan["id"]))


def check_counts(db):
    """listed (different) = seen before + new; new = processed + not processed, and every processed one is a member."""
    for scan in scans(db, "emtia") + scans(db, "dragonomi"):
        if scan["candidates"] is None:
            assert scan["sitemap_unique"] is None and scanlog.members(db, scan["id"]) is None
            continue
        assert scan["sitemap_unique"] == scan["already_seen"] + scan["candidates"] + (scan["baseline_count"] or 0)
        members = set(scanlog.members(db, scan["id"]))
        assert len(members) == scan["candidates"]
        processed = {r[0] for r in q(db, "SELECT url_id FROM eye_items WHERE scan_id = ?", scan["id"])}
        assert processed <= members


def stop(db, web, **kw):
    with pytest.raises(run.PassStopped) as error:
        go(db, web, **kw)
    return str(error.value)


def listing(web, *names):
    web.set_sitemap(EM, ["old-1", *names])
    for name in names:
        web.pages.setdefault(u(name), EMTIA_FULL)


@pytest.fixture
def started(db, web):
    first_run(db, web, em=("old-1",))
    return web


# --- discovery and historical membership -----------------------------------------------------------------------------------

def test_a_baseline_records_a_count_and_no_candidate(db, web):
    first_run(db, web)
    scan = scans(db)[0]
    assert (scan["outcome"], scan["reason"], scan["baseline_count"], scan["candidates"]) == ("complete", "baseline", 2, 0)
    assert scan["finished_at"] and seen_as_new(db, scan) == [] and q(db, "SELECT count(*) FROM eye_urls") == [(0,)]


def test_every_scan_keeps_exactly_which_addresses_it_saw(db, started):
    web = started
    for names in (["a", "b"], ["b", "c"], ["a", "b", "c"]):      # 'a' goes away and comes back
        listing(web, *names)
        go(db, web, cap=0)
    history = scans(db)[1:]
    assert [seen_as_new(db, s) for s in history] == [["a", "b"], ["b", "c"], ["a", "b", "c"]]
    assert q(db, "SELECT count(*) FROM eye_urls") == [(3,)]              # each address once, however often it was seen
    assert [items(db, s) for s in history] == [[], [], []] and {s["reason"] for s in history} == {"cap"}
    check_counts(db)


def test_repeated_guard_trips_keep_every_pending_address_and_add_no_rows(db, started):
    web = started
    names = [f"n{i}" for i in range(8)]
    listing(web, *names)
    web.calls.clear()
    sets = []
    for _ in range(3):
        stop(db, web, guard=5)
        sets.append((q(db, "SELECT count(*) FROM eye_candidate_sets"), q(db, "SELECT count(*) FROM eye_urls")))
    assert sets == [sets[0]] * 3 and sets[0][1] == [(8,)]
    history = scans(db)[1:]
    assert [seen_as_new(db, s) for s in history] == [sorted(names)] * 3
    assert [(s["outcome"], s["reason"], s["candidates"]) for s in history] == [("partial", "guard", 8)] * 3
    assert not [url for url, _ in web.calls if url.endswith("/n0/")]        # no page was fetched
    check_counts(db)


def test_a_new_address_under_a_tripped_guard_adds_only_itself_and_one_set(db, started):
    web = started
    listing(web, *[f"n{i}" for i in range(8)])
    stop(db, web, guard=5)
    before = q(db, "SELECT count(*), sum(length(data)) FROM eye_candidate_sets")
    listing(web, *[f"n{i}" for i in range(9)])
    stop(db, web, guard=5)
    assert q(db, "SELECT count(*) FROM eye_urls") == [(9,)]
    assert q(db, "SELECT count(*) FROM eye_candidate_sets")[0][0] == before[0][0] + 1
    assert [len(seen_as_new(db, s)) for s in scans(db)[1:]] == [8, 9]


def test_a_large_set_is_stored_compactly_and_comes_back_exactly(db):
    ids = list(range(1, 3001)) + [5000, 9000]
    set_id = scanlog._save_set(db, ids)
    n, data = q(db, "SELECT n, data FROM eye_candidate_sets WHERE id = ?", set_id)[0]
    assert n == len(ids) and scanlog.decode_set(data) == ids and len(data) < 200
    assert scanlog._save_set(db, list(reversed(ids))) == set_id


# --- outcomes and reconciliation -------------------------------------------------------------------------------------------

def test_every_page_outcome_is_an_item_and_the_counts_add_up(db, started):
    web = started
    listing(web, "cut", "empty", "full", "gloss", "gone", "server")
    web.pages.update({u("cut"): EMTIA_GATED, u("empty"): EMPTY, u("gone"): 404, u("server"): 500,
                      u("gloss"): page('<article class="ghost-content"><p>x</p></article>', tags=("Emtia Sözlüğü",))})
    result = go(db, web)
    scan = scans(db)[-1]
    assert items(db, scan) == [("cut", "text_missing", None), ("empty", "empty", None), ("full", "read", None),
                               ("gloss", "glossary", None), ("gone", "gone", None), ("server", "failed", "http_error")]
    assert (scan["outcome"], scan["reason"], scan["candidates"]) == ("partial", "item_failures", 6)
    assert q(db, "SELECT how FROM eye_seen WHERE url = ?", u("empty")) == [("read",)]       # what is saved did not change
    assert result.tally["emtia"].read == 2 and result.tally["emtia"].empty == 1
    check_counts(db)


def test_a_failed_page_that_works_next_time_is_one_address_with_two_attempts(db, started):
    web = started
    listing(web, "a")
    web.pages[u("a")] = http_error()
    go(db, web)
    web.pages[u("a")] = EMTIA_FULL
    go(db, web)
    assert q(db, "SELECT count(*) FROM eye_urls") == [(1,)]
    assert q(db, "SELECT result, reason FROM eye_items ORDER BY id") == [("failed", "fetch_error"), ("read", None)]
    assert seen_as_new(db, scans(db)[-1]) == ["a"] and scans(db)[-1]["outcome"] == "complete"


def http_error():
    from agents.eye import http
    return http.FetchError("boom")


def test_an_address_listed_twice_is_read_once(db, started):
    web = started
    web.set_sitemap(EM, ["old-1", "a", "a"])
    web.pages[u("a")] = EMTIA_FULL
    web.calls.clear()
    result = go(db, web)
    assert [url for url, _ in web.calls].count(u("a")) == 1 and result.tally["emtia"].read == 1
    scan = scans(db)[-1]
    assert (scan["sitemap_total"], scan["sitemap_unique"], scan["candidates"]) == (3, 2, 1)


def test_the_guard_still_counts_an_address_listed_twice_twice(db, started):
    started.set_sitemap(EM, ["old-1", "a", "a", "b"])
    assert "3 new addresses" in stop(db, started, guard=2)


def test_a_page_the_parser_cannot_take_does_not_block_the_later_ones(db, started):
    web = started
    web.set_sitemap(EM, ["old-1", "deep", "later"], {"deep": "2026-10-11T00:00:00Z", "later": "2026-10-12T00:00:00Z"})
    web.pages[u("deep")] = "<div>" * 5000 + "</div>" * 5000
    web.pages[u("later")] = EMTIA_FULL
    result = go(db, web)
    assert items(db, scans(db)[-1]) == [("deep", "failed", "parse_error"), ("later", "read", None)]
    assert result.tally["emtia"].failed == 1
    assert q(db, "SELECT count(*) FROM eye_seen WHERE url = ?", u("deep")) == [(0,)]        # tried again next pass


def test_skipped_by_accept_many_is_recorded_and_closed(db, started):
    web = started
    names = [f"n{i:02d}" for i in range(12)]
    listing(web, *names)
    go(db, web, guard=5, cap=2, accept_many=True)
    scan = scans(db)[-1]
    results = [r for _, r, _ in items(db, scan)]
    assert results.count("skipped") == 8 and results.count("read") == 2 and scan["accept_many"] == 1
    assert (scan["outcome"], scan["reason"]) == ("partial", "cap")
    check_counts(db)


def test_no_cookie_leaves_the_addresses_pending_with_the_reason(db, started):
    listing(started, "a")
    run.run_pass(db, cookies={"emtia": "", "dragonomi": "d"}, fetch=started, sleep=lambda s: None, pause=lambda a, b: a)
    scan = scans(db)[-1]
    assert (scan["outcome"], scan["reason"], scan["candidates"]) == ("partial", "no_cookie", 1) and items(db, scan) == []


def test_a_block_on_a_page_marks_the_item_and_both_sources(db, started):
    from agents.eye import http
    web = started
    listing(web, "a", "b", "c")
    web.set_sitemap(DR, ["old-3", "d"])
    web.pages[u("d", DR)] = EMTIA_FULL
    web.pages[u("a")] = http.Blocked("429")
    stop(db, web)
    emtia, dragonomi = scans(db)[-1], scans(db, "dragonomi")[-1]
    assert items(db, emtia) == [("a", "failed", "blocked")] and (emtia["outcome"], emtia["reason"]) == ("partial", "blocked")
    assert (dragonomi["outcome"], dragonomi["reason"]) == ("partial", "other_source_stopped")
    check_counts(db)


def test_a_blocked_first_sitemap_leaves_the_second_source_visibly_not_accessed(db, started):
    from agents.eye import http
    started.pages[EM.posts_sitemap] = http.Blocked("403")
    stop(db, started)
    emtia, dragonomi = scans(db)[-1], scans(db, "dragonomi")[-1]
    assert (emtia["outcome"], emtia["reason"], emtia["candidates"]) == ("failed", "blocked", None)
    assert (dragonomi["outcome"], dragonomi["reason"], dragonomi["started_at"]) == ("not_attempted", "other_source_stopped", None)


def test_a_broken_sitemap_is_unknown_not_zero_and_keeps_the_status(db, started):
    started.pages[DR.posts_sitemap] = 500
    listing(started, "a")
    stop(db, started)
    dragonomi, emtia = scans(db, "dragonomi")[-1], scans(db)[-1]
    assert (dragonomi["reason"], dragonomi["http_status"], dragonomi["candidates"]) == ("not_a_sitemap", 500, None)
    assert (emtia["outcome"], emtia["reason"], emtia["candidates"]) == ("partial", "other_source_stopped", 1)


def test_two_sources_failing_on_pages(db, started):
    web = started
    listing(web, "a", "b")
    web.set_sitemap(DR, ["old-3", "c"])
    web.pages.update({u("a"): 500, u("b"): 500, u("c", DR): 500})
    stop(db, web)
    assert [s["outcome"] for s in (scans(db)[-1], scans(db, "dragonomi")[-1])] == ["partial", "partial"]
    assert q(db, "SELECT count(*) FROM eye_items WHERE result = 'failed'") == [(3,)]
    check_counts(db)


def test_a_skipped_site_gets_no_scan(db, web):
    web.set_sitemap(EM, ["old-1"])
    go(db, web, skip=["dragonomi"])
    assert q(db, "SELECT DISTINCT site FROM eye_scans") == [("emtia",)]


def test_an_unexpected_crash_closes_the_scans_and_is_not_replaced(db, started, monkeypatch):
    listing(started, "a")

    def boom(*args, **kwargs):
        raise RuntimeError("disk on fire https://x.invalid/?token=SECRET")

    monkeypatch.setattr(run.store, "record", boom)
    with pytest.raises(RuntimeError, match="disk on fire"):
        go(db, started)
    scan = scans(db)[-1]
    assert (scan["outcome"], scan["reason"]) == ("partial", "internal_error") and items(db, scan) == []
    assert q(db, "SELECT count(*) FROM articles") == [(0,)]           # nothing half-saved


def test_a_crash_between_the_article_and_its_item_saves_neither(db, started, monkeypatch):
    listing(started, "a")
    monkeypatch.setattr(run.scanlog, "new_article", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(RuntimeError):
        go(db, started)
    assert q(db, "SELECT count(*) FROM articles") == [(0,)] and q(db, "SELECT count(*) FROM eye_items") == [(0,)]
    assert q(db, "SELECT count(*) FROM eye_seen WHERE url = ?", u("a")) == [(0,)]


def test_the_records_cannot_be_deleted_or_rewritten(db, started):
    listing(started, "a")
    go(db, started)
    for table in ("eye_candidate_sets", "eye_scans", "eye_urls", "eye_items", "eye_processing"):
        with pytest.raises(dbmod.sqlite3.IntegrityError):
            db.execute(f"DELETE FROM {table}")
        db.rollback()
    for sql in ("UPDATE eye_items SET result = 'read'", "UPDATE eye_processing SET status = 'succeeded'",
                "UPDATE eye_scans SET outcome = 'complete'", "UPDATE eye_urls SET safe_url = 'x'"):
        with pytest.raises(dbmod.sqlite3.IntegrityError):
            db.execute(sql)
        db.rollback()


# --- addresses ---------------------------------------------------------------------------------------------------------------

def test_a_query_with_a_secret_is_nowhere_in_the_new_records(db, started):
    from agents.eye import report
    web = started
    secret = f"{EM.base}/private/?token=SECRET123&amp;u=me#part"
    exact = f"{EM.base}/private/?token=SECRET123&u=me"
    web.pages[EM.posts_sitemap] = f'<urlset><url><loc>{secret}</loc><lastmod>2026-10-11T00:00:00Z</lastmod></url></urlset>'
    web.pages[exact] = 500
    go(db, web, ai_stage=True, seclist=tags.SecList(lambda: []))
    web.pages[exact] = EMTIA_GATED
    go(db, web)
    assert q(db, "SELECT safe_url FROM eye_urls") == [(f"{EM.base}/private/",)]
    assert q(db, "SELECT result FROM eye_items ORDER BY id") == [("failed",), ("text_missing",)]       # the retry was matched
    for table in ("eye_scans", "eye_urls", "eye_items", "eye_processing", "eye_candidate_sets"):
        assert "SECRET123" not in str(q(db, f"SELECT * FROM {table}"))
    for mode in ("today", "week", "errors"):
        assert "SECRET123" not in report.build(db, mode)


def test_safe_url_drops_the_user_the_query_and_the_fragment():
    assert scanlog.safe_url("https://me:pw@host.invalid:444/a/b?x=1#y") == "https://host.invalid/a/b"


# --- scheduled passes ---------------------------------------------------------------------------------------------------

def local(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=clock.LOCAL).astimezone(timezone.utc)


@pytest.mark.parametrize("slot, started_at, day", [
    ("07:00", "2026-12-27 07:00", "2026-12-27"), ("07:00", "2026-12-27 06:56", "2026-12-27"),
    ("07:00", "2026-12-27 12:59", "2026-12-27"), ("07:00", "2026-12-27 13:00", None), ("07:00", "2026-12-27 06:00", None),
    ("20:00", "2026-12-28 00:30", "2026-12-27"), ("20:00", "2026-12-28 02:00", None),
])
def test_the_slot_gets_a_day_only_when_there_is_no_doubt(slot, started_at, day):
    assert scanlog.intended_date(slot, local(started_at)) == day


def test_without_the_flag_nothing_is_called_scheduled(db, started, monkeypatch):
    go(db, started, slot="07:00")
    scan = scans(db)[-1]
    assert (scan["triggered_by"], scan["intended_slot"], scan["intended_date"]) == ("unknown", None, None)


def test_a_scheduled_pass_keeps_the_intended_and_the_actual_time_apart(db, started, monkeypatch):
    monkeypatch.setattr(clock, "now_utc", lambda: local("2026-12-27 07:40"))
    go(db, started, triggered_by="scheduled", slot="07:00")
    scan = scans(db)[-1]
    assert (scan["intended_slot"], scan["intended_date"], scan["started_at"]) == ("07:00", "2026-12-27", "2026-12-27T04:40:00Z")
    assert scan["configured_slots"] == ",".join(config.settings()["hours"]["eye"])


@pytest.mark.parametrize("argv, flags, slot, noted", [
    ([], set(), None, 0), (["--accept-many"], {"--accept-many"}, None, 0),
    (["--scheduled", "--slot", "13:00"], {"--scheduled"}, "13:00", 0),
    (["--slot", "7", "--scheduled"], {"--scheduled"}, None, 1), (["--scheduled", "--slot"], {"--scheduled"}, None, 1),
    (["--slot", "25:00", "--scheduled"], {"--scheduled"}, None, 1), (["--slot", "07:00"], set(), None, 1),
])
def test_the_arguments_of_a_pass(argv, flags, slot, noted):
    got_flags, got_slot, notes = cli.parse(argv)
    assert (got_flags, got_slot, len(notes)) == (flags, slot, noted)


def test_an_unknown_argument_still_prints_the_usage(capsys):
    assert cli.main(["--sheduled"]) == 2 and cli.USAGE in capsys.readouterr().out


# --- the warning ---------------------------------------------------------------------------------------------------------

def test_one_unreadable_article_gives_exactly_one_warning(db, started):
    listing(started, "a")
    started.pages[u("a")] = EMTIA_GATED
    text = go(db, started).message()
    assert text.count("WARNING") == 1 and "1 article(s) not readable" in text and "1 page(s) were cut by the paywall" in text
    assert go(db, started).message() is None


def test_a_stopped_pass_still_prints_what_was_lost_then_the_error(db, env, started, monkeypatch, capsys):
    from agents.eye import http
    listing(started, "a", "b")
    started.pages[u("a")] = EMTIA_GATED
    started.pages[u("b")] = http.Blocked("429")
    monkeypatch.setattr(run.http, "fetch", started)
    monkeypatch.setattr(run.time, "sleep", lambda s: None)
    monkeypatch.setattr(run.random, "uniform", lambda a, b: 0)
    monkeypatch.setenv("EMTIA_COOKIE", "e=1")
    monkeypatch.setenv("DRAGONOMI_COOKIE", "d=2")
    real = run.run_pass
    monkeypatch.setattr(run, "run_pass", lambda conn, **kw: real(conn, sleep=lambda s: None, pause=lambda a, b: 0, **kw))
    assert cli.main(["--scheduled", "--slot", "07:00"]) == 1
    out = capsys.readouterr().out
    assert out.index("WARNING") < out.index("ERROR · eye") and out.count("WARNING") == 1
    assert "1 page(s) were cut by the paywall" in out and "blocked us: 429" in out
    assert q(db, "SELECT status FROM runs ORDER BY id DESC LIMIT 1") == [("error",)]
    assert q(db, "SELECT triggered_by, intended_slot FROM eye_scans ORDER BY id DESC LIMIT 1") == [("scheduled", "07:00")]


# --- processing states ---------------------------------------------------------------------------------------------------

def states(db, stage):
    return q(db, "SELECT status, reason, will_retry FROM eye_processing WHERE stage = ? AND (article_id IS NOT NULL OR tag IS NOT NULL)"
                 " ORDER BY id", stage)


def notes(db):
    return q(db, "SELECT stage, reason FROM eye_processing WHERE article_id IS NULL AND tag IS NULL ORDER BY id")


def model(monkeypatch, line=LINE, names=("BHP",), tag_answer=None, fail=None):
    def handler(job, system, prompt):
        if "TAGS:\n" in prompt:
            asked = [d["tag"] for d in json.JSONDecoder().raw_decode(prompt.split("TAGS:\n", 1)[1])[0]]
            return tag_answer(asked) if tag_answer else [{"tag": t, "kind": "other"} for t in asked]
        if system == companies.SYSTEM:
            return list(names) if isinstance(names, tuple) else names
        return line
    return FakeAI(handler).install(monkeypatch)


def companies_on(monkeypatch):
    real = config.settings
    monkeypatch.setattr(config, "settings", lambda: {**real(), "eye": {**real()["eye"], "extract_companies": True}})


def ai_pass(db, web, seclist=None):
    return go(db, web, ai_stage=True, seclist=seclist or tags.SecList(lambda: []))


def one_post(web, body=None):
    listing(web, "a")
    web.pages[u("a")] = body or page('<article class="ghost-content"><p>BHP cut copper output this week.</p></article>')


def test_success_is_recorded_for_every_stage(db, started, monkeypatch):
    companies_on(monkeypatch)
    model(monkeypatch)
    one_post(started)
    ai_pass(db, started)
    assert states(db, "summary") == [("pending", None, None), ("started", None, None), ("succeeded", None, None)]
    assert states(db, "companies") == [("pending", None, None), ("started", None, None), ("succeeded", None, None)]
    assert states(db, "inbox") == [("pending", None, None), ("succeeded", None, None)]
    assert [s for s, _, _ in states(db, "tags")].count("succeeded") == 3 and notes(db) == []      # Petrol, Asya, BHP


@pytest.mark.parametrize("names, reason", [((), "none_found"), (("Glencore",), "names_not_in_text")])
def test_no_company_found_is_success_with_nothing(db, started, monkeypatch, names, reason):
    companies_on(monkeypatch)
    model(monkeypatch, names=names)
    one_post(started)
    ai_pass(db, started)
    assert states(db, "companies")[-1] == ("succeeded_empty", reason, None)


def test_nothing_to_deliver_is_said(db, started, monkeypatch):
    model(monkeypatch)
    ai_pass(db, started)
    assert q(db, "SELECT status FROM eye_processing WHERE stage = 'inbox' ORDER BY id DESC LIMIT 1") == [("succeeded_empty",)]


def test_a_cut_page_is_not_attempted_never_successful(db, started, monkeypatch):
    companies_on(monkeypatch)
    model(monkeypatch)
    one_post(started, EMTIA_GATED)
    ai_pass(db, started)
    assert states(db, "summary") == states(db, "companies") == [("not_attempted", "no_full_text", None)]
    assert states(db, "inbox") == [("not_attempted", "no_summary", None)]


def test_a_switched_off_step_is_not_attempted(db, started, monkeypatch):
    model(monkeypatch)
    one_post(started)
    ai_pass(db, started)
    assert states(db, "companies") == [("not_attempted", "stage_disabled", None)]


def test_an_unusable_summary_is_a_failure_that_will_be_retried(db, started, monkeypatch):
    model(monkeypatch, line="")
    one_post(started)
    result = ai_pass(db, started)
    assert states(db, "summary")[-1] == ("failed", "unusable_answer", 1)
    assert states(db, "inbox") == [("not_attempted", "no_summary", None)]
    assert "Processing failures: 1 (summary 1)" in result.message()


def test_every_model_cut_is_a_failure_and_stores_no_empty_company_list(db, started, monkeypatch):
    companies_on(monkeypatch)

    def every_model_cut(*args, **kwargs):
        raise ai.AIError("cut", outcomes=("cut", "cut"))

    monkeypatch.setattr(ai, "call", every_model_cut)
    one_post(started)
    ai_pass(db, started)
    assert states(db, "summary")[-1] == ("failed", "all_models_cut", 1)
    assert states(db, "companies")[-1] == ("failed", "all_models_cut", 1)
    assert q(db, "SELECT companies FROM articles") == [(None,)]          # not "asked, none found"


def test_an_unusable_company_answer_is_a_failure_that_is_retried(db, started, monkeypatch):
    companies_on(monkeypatch)
    model(monkeypatch, names="not a list")
    one_post(started)
    ai_pass(db, started)
    assert states(db, "companies")[-1] == ("failed", "unusable_answer", 1)


def test_with_no_model_the_one_asked_fails_and_the_rest_stay_pending(db, started, monkeypatch):
    listing(started, "a", "b")

    def down(*args, **kwargs):
        raise ai.AIError("no key", outcomes=("refused",))

    monkeypatch.setattr(ai, "call", down)
    ai_pass(db, started)
    latest = dict(q(db, "SELECT article_id, status FROM eye_processing WHERE stage = 'summary' AND article_id IS NOT NULL ORDER BY id"))
    assert sorted(latest.values()) == ["failed", "pending"]
    assert ("summary", "model_unavailable") in notes(db) and ("tags", "model_unavailable") in notes(db)
    assert {s for s, _, _ in states(db, "tags")} == {"pending", "started", "failed"}


def test_a_pass_that_stops_before_the_ai_stage_says_so(db, started):
    from agents.eye import http
    listing(started, "a", "b")
    started.pages[u("b")] = http.Blocked("429")
    stop(db, started, ai_stage=True)
    assert notes(db) == [(s, "pass_stopped") for s in ("summary", "companies", "tags", "inbox")]
    assert states(db, "summary") == [("pending", None, None)]


@pytest.mark.parametrize("answer, expected", [
    (lambda asked: [], ("failed", "unusable_answer", 1)),
    (lambda asked: [{"tag": asked[0], "kind": "other"}], ("failed", "not_answered", 1)),
    (lambda asked: [{"tag": t, "kind": "company"} for t in asked], ("succeeded", "needs_you", None)),
])
def test_tag_states(db, started, monkeypatch, answer, expected):
    model(monkeypatch, tag_answer=answer)
    one_post(started)
    ai_pass(db, started)
    assert expected in states(db, "tags")


def test_sec_unavailable_fails_the_tags_and_they_are_retried(db, started, monkeypatch):
    model(monkeypatch, tag_answer=lambda asked: [{"tag": t, "kind": "company", "us_listed": True, "ticker": "X"} for t in asked])
    one_post(started)

    def down():
        raise OSError("sec down")

    ai_pass(db, started, seclist=tags.SecList(down))
    assert states(db, "tags")[-1] == ("failed", "sec_unavailable", 1)


def test_an_inbox_that_cannot_be_written_is_a_failure_and_still_an_error(db, started, monkeypatch):
    model(monkeypatch)
    one_post(started)
    monkeypatch.setattr(run.inbox, "append", lambda items: (_ for _ in ()).throw(OSError("no drive")))
    result = run.Result()
    with pytest.raises(OSError):
        go(db, started, ai_stage=True, seclist=tags.SecList(lambda: []), result=result)
    assert states(db, "inbox")[-1] == ("failed", "write_error", 1) and result.failures == {"inbox": 1}
    assert "Processing failures: 1 (inbox 1)" in "\n".join(result.warning())


def test_a_crash_during_a_model_call_leaves_started_never_success(db, started, monkeypatch):
    one_post(started)

    def crash(*args, **kwargs):
        raise RuntimeError("killed")

    monkeypatch.setattr(run.sentence, "write", crash)
    with pytest.raises(RuntimeError):
        ai_pass(db, started)
    assert states(db, "summary")[-1] == ("started", None, None)


def test_no_write_is_open_while_the_model_is_asked(db, started, monkeypatch):
    companies_on(monkeypatch)
    open_writes = []

    def handler(job, system, prompt):
        open_writes.append(db.in_transaction)
        if "TAGS:\n" in prompt:
            return []
        return ["BHP"] if system == companies.SYSTEM else LINE

    FakeAI(handler).install(monkeypatch)
    one_post(started)
    ai_pass(db, started)
    assert open_writes and not any(open_writes)


# --- migration -------------------------------------------------------------------------------------------------------------

def test_step_20_adds_tables_and_leaves_every_old_row(env):
    env["data"].mkdir(parents=True)
    conn = dbmod._open(env["data"] / "old.sqlite")
    try:
        dbmod.upgrade(conn, [(n, sql) for n, sql in migrations.STEPS if n <= 19])
        conn.execute("INSERT INTO articles (url, site, title, sentence, created_at) VALUES ('https://x.invalid/a', 'emtia', 't', '', 'x')")
        conn.execute("INSERT INTO eye_seen (url, site, seen_at, how) VALUES ('https://x.invalid/a', 'emtia', 'x', 'read')")
        conn.commit()
        before = {name: conn.execute(f"SELECT * FROM {name}").fetchall() for name in dbmod.tables(conn)}
        assert dbmod.upgrade(conn, [(n, sql) for n, sql in migrations.STEPS if n <= 20]) == [20]
        for name, old in before.items():
            assert conn.execute(f"SELECT * FROM {name}").fetchall() == old
        new = {"eye_candidate_sets", "eye_scans", "eye_urls", "eye_items", "eye_processing"}
        assert set(dbmod.tables(conn)) - set(before) == new
        assert all(conn.execute(f"SELECT count(*) FROM {name}").fetchone() == (0,) for name in new)      # nothing invented
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        # the previous program on the upgraded database: its upgrade finds nothing, its writes still work
        assert dbmod.upgrade(conn, [(n, sql) for n, sql in migrations.STEPS if n <= 19]) == []
        conn.execute("INSERT OR IGNORE INTO articles (url, site, title, created_at) VALUES ('https://x.invalid/b', 'emtia', 't', 'x')")
        conn.commit()
    finally:
        conn.close()
