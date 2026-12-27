"""One Eye pass (roadmap, Agent 1 rules 2–4 and 10–12).

For each site: ask the posts sitemap (no cookie). The first time a site is seen, every address is recorded as seen and nothing
is read (the baseline). Later, an address not in `eye_seen` is new. New addresses are read slowly with my cookie, the two sites
in turn, the oldest first, at most `cap` pages for the pass. A block stops the pass at once. Nothing is printed on a quiet pass.

Every pass also records what it did (`scanlog.py`); `python -m agents.eye.report` reads it."""

from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass, field

from agents.eye import companies, http, inbox, recovery, scanlog, sentence, sitemap, store, tags
from agents.eye.extract import is_glossary, parse_post
from agents.eye.sites import SITES, Site
from shared import ai, config, notify

CAP = 80                   # pages per pass (Agent 1 rule 4)
GUARD = 200                # more new addresses than this in one pass → read none (my decision, 2026-10-11)
PAUSE_S = (20, 30)         # seconds between two requests
MAX_FAILS_IN_A_ROW = 3     # network errors, or pages whose body could not be found
COOKIE_WARN_AFTER = 5      # this many cut pages in a row with a cookie set → "the cookie has probably expired" (my decision, 2026-10-12)


class PassStopped(RuntimeError):
    """The pass ended early on purpose; the message goes to Telegram as an error. `reason`: the code saved with the scan;
    `site`: the source that caused it (None = the whole pass)."""

    def __init__(self, message: str, reason: str = "internal_error", site: str | None = None):
        super().__init__(message)
        self.reason, self.site = reason, site


@dataclass
class Tally:
    read: int = 0
    text_missing: int = 0      # the page was cut (a gate block)
    glossary: int = 0
    gone: int = 0
    failed: int = 0
    baseline: int = 0
    waiting: int = 0           # new addresses left for the next pass
    skipped: int = 0           # older new addresses marked as seen without reading (`--accept-many` after a big jump)
    empty: int = 0             # read, not cut, but the body holds no text (also counted in `read`)
    note: str = ""


SENTENCES_PER_PASS = 120   # sentences written in one pass (the new posts of a pass are at most CAP; the rest are earlier failures)


@dataclass
class Result:
    tally: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)      # the AI stage: a problem worth a message
    sentences: int = 0
    companies_asked: int = 0
    tags_classified: int = 0
    tags_waiting: int = 0
    failures: dict = field(default_factory=dict)   # stage → processing failures of this pass
    recovered: int = 0                             # cut or empty articles whose full text was read now
    gave_up: dict = field(default_factory=dict)    # stage → items that used up their retries in this pass

    def warning(self) -> list[str]:
        """One block for everything this pass could not read or process. Empty when nothing was lost."""
        lines, lost = [], 0
        for key, t in self.tally.items():
            name = SITES[key].name
            if t.text_missing:
                lines.append(f"{name}: {t.text_missing} page(s) were cut by the paywall (text_missing) of {t.read + t.text_missing} read.")
            if t.empty:
                lines.append(f"{name}: {t.empty} page(s) had no text in the post body.")
            if t.gone:
                lines.append(f"{name}: {t.gone} page(s) are gone (404/410).")
            if t.failed:
                lines.append(f"{name}: {t.failed} page(s) could not be fetched or read; they are tried again next pass.")
            lost += t.text_missing + t.empty + t.gone + t.failed
        if self.failures:
            parts = ", ".join(f"{stage} {n}" for stage, n in sorted(self.failures.items()))
            lines.append(f"Processing failures: {sum(self.failures.values())} ({parts}).")
        if self.gave_up:
            parts = ", ".join(f"{stage} {n}" for stage, n in sorted(self.gave_up.items()))
            lines.append(f"Retries used up, not tried again: {sum(self.gave_up.values())} ({parts}).")
        if not lines:
            return []
        return [f"WARNING — {lost} article(s) not readable in this pass:" if lost else "WARNING — processing problems in this pass:",
                *lines, "Details: python -m agents.eye.report errors"]

    def message(self) -> str | None:
        """A quiet pass says nothing; a baseline, a gated page, a failure or a skipped site does."""
        lines = []
        for key, t in self.tally.items():
            name = SITES[key].name
            if t.baseline:
                lines.append(f"{name}: first run — {t.baseline:,} addresses recorded as seen, nothing read.")
            if t.skipped:
                lines.append(f"{name}: {t.skipped:,} older new addresses were marked as seen without being read (the newest ones were kept).")
            if t.note:
                lines.append(f"{name}: {t.note}")
        lines += self.notes
        lines += self.warning()
        return notify.message("EYE · pass", lines) if lines else None


class _Pacer:
    def __init__(self, sleep, pause):
        self.sleep, self.pause, self.started = sleep, pause, False

    def wait(self) -> None:
        if self.started:
            self.sleep(self.pause(*PAUSE_S))
        self.started = True


def run_pass(conn, *, sites: dict | None = None, cookies: dict | None = None, fetch=None, sleep=time.sleep,
             pause=random.uniform, cap: int = CAP, guard: int = GUARD, accept_many: bool = False, ai_stage: bool = False,
             run=None, seclist: tags.SecList | None = None, skip=(), triggered_by: str = "unknown", slot: str | None = None,
             result: Result | None = None) -> Result:
    """`result`: filled as the pass goes, so the caller still has the counts when the pass raises."""
    sites = SITES if sites is None else sites
    sites = {key: site for key, site in sites.items() if key not in set(skip)}      # a skipped site is not touched at all
    cookies = {k: os.environ.get(s.cookie_env, "").strip() for k, s in sites.items()} if cookies is None else cookies
    fetch = http.fetch if fetch is None else fetch
    result = Result() if result is None else result
    result.tally = {key: Tally() for key in sites}
    run_id = getattr(run, "id", None)
    log = scanlog.ScanLog(conn, sites, run_id=run_id, triggered_by=triggered_by, slot=slot, accept_many=accept_many)
    mark, recovery_mark = scanlog.last_processing_id(conn), recovery.last_id(conn)
    book, pacer = recovery.Book(conn, run_id), _Pacer(sleep, pause)
    try:
        taken = _collect(conn, log, result, sites, cookies, fetch, pacer, cap, guard, accept_many, run_id)
    except BaseException as error:
        stopped = getattr(error, "reason", "internal_error" if isinstance(error, Exception) else "interrupted")
        log.close_after_error(stopped, getattr(error, "site", None))
        if ai_stage:
            scanlog.stages_not_run(conn, run_id, "pass_stopped")
        raise
    log.close()
    try:
        try:
            # cut and empty articles of earlier passes, within what is left of this pass's page limit
            result.recovered = recovery.read_again(book, sites, cookies, fetch, pacer, room=cap - taken,
                                                   scan_ids=list(log.ids.values()), companies_on=_companies_on())
        except recovery.Blocked as error:
            if ai_stage:
                scanlog.stages_not_run(conn, run_id, "pass_stopped")
            raise PassStopped(f"{sites[error.site].name} blocked us while a cut article was read again: {error}. Nothing more was "
                              "asked. Wait, then run it again.", "blocked", error.site) from None
        if ai_stage:
            try:
                after_reading(conn, result, run=run, seclist=seclist, book=book)
            finally:
                result.failures = scanlog.failures_since(conn, mark, run_id)
    finally:
        if not conn.in_transaction:
            result.gave_up = recovery.exhausted_since(conn, recovery_mark)
    return result


def _companies_on() -> bool:
    return bool((config.settings().get("eye") or {}).get("extract_companies"))


def _collect(conn, log, result: Result, sites, cookies, fetch, pacer, cap, guard, accept_many, run_id) -> int:
    """The sitemaps, then the slow reading. Returns how many pages were asked."""
    companies_on = _companies_on()
    queues: dict[str, list[str]] = {}
    for key, site in sites.items():
        pacer.wait()
        log.start(key)
        status = None
        try:
            answer = fetch(site.posts_sitemap, timeout=90)
            status = answer.status
            entries = sitemap.posts(site, answer.body)
        except http.Blocked as error:
            log.discovery_failed(key, "blocked", status)
            raise PassStopped(f"{site.name} blocked us: {error}. Nothing more was asked. Wait, then run it again.",
                              "blocked", key) from None
        except (http.FetchError, ValueError) as error:
            reason = "fetch_error" if isinstance(error, http.FetchError) else "not_a_sitemap"
            log.discovery_failed(key, reason, status)
            raise PassStopped(f"{site.name}: the sitemap could not be read: {error}", reason, key) from None
        seen = store.known(conn, key)
        if not seen:
            log.baseline(key, [e.url for e in entries], status)
            result.tally[key].baseline = len(entries)
            continue
        queues[key] = [e.url for e in sorted((e for e in entries if e.url not in seen), key=lambda e: (e.lastmod, e.url))]
        log.discovered(key, http_status=status, urls=[e.url for e in entries], new=queues[key])

    total_new = sum(len(q) for q in queues.values())
    if total_new > guard and not accept_many:
        for key, queue in queues.items():
            if queue:
                log.hold(key, "guard")
        raise PassStopped(
            f"Unusual number of new posts: {total_new} new addresses (the limit is {guard}). None was read. "
            "If the site is fine (for example the Air was off for days), run `python -m agents.eye --accept-many`.",
            "guard",
        )

    queues = {key: list(dict.fromkeys(queue)) for key, queue in queues.items()}   # an address listed twice is read once

    if accept_many and total_new > guard:
        # A catch-up after a big jump (Air off for days, a site opened late): keep the newest addresses so that what is left after this pass
        # stays under the guard, and mark the older ones as seen. Otherwise the rest stays "new" and every following scheduled pass trips
        # the guard again (audit 2026-10-14, #2).
        keep = cap + guard // max(1, len(queues))
        for key, queue in queues.items():
            if len(queue) > keep:
                log.skip(key, queue[:-keep])
                result.tally[key].skipped = len(queue) - keep
                queues[key] = queue[-keep:]

    for key in list(queues):
        if not cookies.get(key):
            result.tally[key].note = f"{sites[key].cookie_env} is not set in .env, so this site was not read."
            result.tally[key].waiting = len(queues.pop(key))
            if result.tally[key].waiting:
                log.hold(key, "no_cookie")

    taken, fails_in_a_row = 0, 0
    while taken < cap and any(queues.values()):
        for key in list(queues):
            if taken >= cap or not queues[key]:
                continue
            site, tally = sites[key], result.tally[key]
            url = queues[key].pop(0)
            taken += 1
            pacer.wait()
            try:
                answer = fetch(url, cookie=cookies[key])
            except http.Blocked as error:
                log.item(key, url, "failed", "blocked")
                raise PassStopped(f"{site.name} blocked us: {error}. Nothing more was asked. Read so far this pass: "
                                  f"{sum(t.read + t.text_missing for t in result.tally.values())}.", "blocked", key) from None
            except http.FetchError:
                log.item(key, url, "failed", "fetch_error")
                tally.failed += 1
                fails_in_a_row = _fail(fails_in_a_row, key, site, "the network failed")
                continue
            if answer.status in (404, 410):
                store.record(conn, key, url, "gone", commit=False)
                log.item(key, url, "gone", http_status=answer.status)
                tally.gone += 1
                fails_in_a_row = 0
                continue
            if answer.status != 200:
                log.item(key, url, "failed", "http_error", http_status=answer.status)
                tally.failed += 1
                fails_in_a_row = _fail(fails_in_a_row, key, site, f"HTTP {answer.status}")
                continue
            try:
                post = parse_post(answer.text, site)
                glossary = is_glossary(post, site)
            except Exception:  # noqa: BLE001 — one page the parser cannot take must not stop every later post, pass after pass
                log.item(key, url, "failed", "parse_error", http_status=answer.status)
                tally.failed += 1
                fails_in_a_row = _fail(fails_in_a_row, key, site, "the page could not be parsed")
                continue
            if post.body_selector is None and not post.gated:
                log.item(key, url, "failed", "body_not_found", http_status=answer.status)
                tally.failed += 1      # not recorded in eye_seen: after a fix it is read again
                fails_in_a_row = _fail(fails_in_a_row, key, site, "the post body was not found; the page layout may have changed")
                continue
            fails_in_a_row = 0
            if glossary:
                store.record(conn, key, url, "glossary", commit=False)
                log.item(key, url, "glossary", http_status=answer.status)
                tally.glossary += 1
                continue
            # the article, the seen address, the scan's item and what the article waits for: one transaction
            how = "text_missing" if post.text_missing else "read"
            empty = not post.text_missing and not post.text.strip()
            article_id, saved = store.record(conn, key, url, how, post, commit=False)
            log.item(key, url, "empty" if empty else how, http_status=answer.status, article_id=article_id, commit=False)
            if saved:
                scanlog.new_article(conn, run_id, article_id, post, companies_on=companies_on)
            conn.commit()
            if post.text_missing:
                tally.text_missing += 1
            else:
                tally.read += 1
                tally.empty += empty

    for key, queue in queues.items():
        result.tally[key].waiting = len(queue)
    for key, site in sites.items():
        if cookies.get(key) and result.tally[key].text_missing and _cookie_looks_expired(conn, key):
            result.notes.append(f"{site.name}: the last {COOKIE_WARN_AFTER} pages in a row were cut by the paywall. The login cookie has "
                                f"probably expired and needs renewing (python -m agents.eye.set_cookie {key}).")
    return taken


def _cookie_looks_expired(conn, key: str) -> bool:
    """The newest COOKIE_WARN_AFTER pages that were read or cut are all cut: with a valid login that does not happen (my decision, 2026-10-12)."""
    rows = conn.execute("SELECT how FROM eye_seen WHERE site = ? AND how IN ('read', 'text_missing') ORDER BY seen_at DESC, rowid DESC LIMIT ?",
                        (key, COOKIE_WARN_AFTER)).fetchall()
    return len(rows) == COOKIE_WARN_AFTER and all(row[0] == "text_missing" for row in rows)


def after_reading(conn, result: Result, *, run=None, seclist: tags.SecList | None = None, book: recovery.Book | None = None) -> None:
    """The AI stage, after the slow reading: the sentences, then the new tags, then the Inbox list. An AI problem never loses a page:
    the post is already saved. New work goes first; what failed before is retried a bounded number of times (`recovery.py`)."""
    run_id = getattr(run, "id", None)
    book = book or recovery.Book(conn, run_id)
    written = []
    failed_before, busy = recovery.unfinished(conn, "summary", run_id)
    wanted = "SELECT id, site, title, url, full_text FROM articles WHERE {} AND text_missing = 0 AND length(full_text) > 0 ORDER BY id {}"
    fresh = [row for row in conn.execute(wanted.format("sentence IS NULL", ""))
             if row[0] not in failed_before and row[0] not in busy][:SENTENCES_PER_PASS]
    # '' = given up on: retried only where a record says it failed; an older '' says nothing and is left alone
    again = {row[0]: row for row in conn.execute(wanted.format("coalesce(sentence, '') = ''", "DESC")) if row[0] in failed_before}
    retries = book.due("summary", list(again))[:book.limits.per_pass]
    for article_id, site, title, url, text in fresh + [again[i] for i in retries]:
        def state(stage: str, status: str, reason: str | None = None, will_retry: bool | None = None, commit: bool = False) -> None:
            scanlog.processing(conn, run_id, stage, status, article_id=article_id, reason=reason, will_retry=will_retry, commit=commit)

        attempt = None
        if article_id in again:
            attempt = book.claim("summary", article_id)
            if attempt is None:
                continue
        state("summary", "started", commit=True)        # before the model is asked: no write is open across the call
        problem = None
        try:
            line = sentence.write(title, text, run=run, conn=conn)
        except ai.AIError as error:
            if not error.only_cut:
                reason = "model_unavailable" if error.outcomes else recovery.NOTHING_SENT
                if attempt is not None:
                    left = book.finish("summary", article_id, attempt, "failed" if error.outcomes else "not_sent", reason)
                else:
                    left = not error.outcomes or book.first_try_left()
                state("summary", "failed", reason, left)
                scanlog.processing(conn, run_id, "summary", "not_attempted", reason=reason)
                result.notes.append(f"Sentences stopped: {error}. They are written in the next pass.")
                break
            line, problem = "", "all_models_cut"   # every model was cut on this one post (audit 2026-10-14, #1): give up on it, do not stop the others
        except ValueError:
            line, problem = "", "unusable_answer"  # two unusable answers: given up on this post ('' is not NULL, so it is not asked again)
        conn.execute("UPDATE articles SET sentence = ? WHERE id = ?", (line, article_id))
        if line:
            if attempt is not None:
                book.finish("summary", article_id, attempt, "succeeded")
            state("summary", "succeeded")
            state("inbox", "pending")
            written.append({"site": site, "title": title, "sentence": line, "url": url, "article_id": article_id})
        else:
            left = book.finish("summary", article_id, attempt, "failed", problem) if attempt is not None else book.first_try_left()
            state("summary", "failed", problem, left)
            state("inbox", "not_attempted", "no_summary")
        conn.commit()
    result.sentences = len(written)
    if (config.settings().get("eye") or {}).get("extract_companies"):      # off until I have read a trial (roadmap Agent 1 rule 20)
        found = companies.fill(conn, run, book=book)
        result.companies_asked = found.asked
        if found.note:
            result.notes.append(found.note)
    stats = tags.classify_new(conn, run, seclist=seclist, book=book)
    result.tags_classified, result.tags_waiting = stats.classified, stats.waiting
    if stats.note:
        result.notes.append(stats.note)
    deliver(conn, run_id, written, book=book)


def deliver(conn, run_id, written: list[dict], *, book: recovery.Book | None = None) -> None:
    """The Inbox list, and what became of each line. "Delivered" means written to the Drive folder on this machine. Lines that
    never got there are written with this pass's, unless a file already lists them."""
    book = book or recovery.Book(conn, run_id)
    again = recovery.redeliver(book, {item["article_id"] for item in written}, inbox.holds)
    tries = {item["article_id"]: attempt for item, attempt in again}
    lines = written + [item for item, _ in again]
    try:
        inbox.append(lines)
    except Exception:
        for item in lines:
            article_id = item["article_id"]
            left = (book.finish("inbox", article_id, tries[article_id], "failed", "write_error") if article_id in tries
                    else book.first_try_left())
            scanlog.processing(conn, run_id, "inbox", "failed", article_id=article_id, reason="write_error", will_retry=left,
                               commit=False)
        conn.commit()
        raise
    for item in lines:
        if item["article_id"] in tries:
            book.finish("inbox", item["article_id"], tries[item["article_id"]], "succeeded")
        scanlog.processing(conn, run_id, "inbox", "succeeded", article_id=item["article_id"], commit=False)
    if not lines:
        scanlog.processing(conn, run_id, "inbox", "succeeded_empty", reason="nothing_to_deliver", commit=False)
    conn.commit()


def _fail(count: int, key: str, site: Site, why: str) -> int:
    count += 1
    if count >= MAX_FAILS_IN_A_ROW:
        raise PassStopped(f"{site.name}: {MAX_FAILS_IN_A_ROW} pages in a row failed ({why}). The pass stopped; "
                          "the failed pages are tried again next pass.", "fail_streak", key)
    return count
