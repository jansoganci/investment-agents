"""Recovery of what a pass left incomplete (docs/DAILY_RADAR_PLAN.md, "P1.1").

Rules: only what step 20 recorded as cut, empty, failed or interrupted is taken up (nothing older, nothing ambiguous). Each item
has a bounded number of retries per stage, counted in `eye_recovery` before the retry is made; when they are used up an
'exhausted' row says so and it is not asked again. A recorded outcome is never changed: a recovery adds rows. An article's cut text
is kept in `eye_originals` before the full text takes its place."""

from __future__ import annotations

from datetime import timedelta

from agents.eye import http, scanlog
from agents.eye.extract import is_glossary, parse_post
from shared import clock, config, runlog

NOTHING_SENT = "nothing_sent"        # the AI client refused before asking anyone (the monthly limit): not a try
ENDED = ("succeeded", "closed", "exhausted")


class Limits:
    def __init__(self):
        given = (config.settings().get("eye") or {}).get("recovery") or {}
        self.max_attempts = int(given.get("max_attempts", 3))
        self.gap = timedelta(hours=float(given.get("hours_between", 20)))
        self.per_pass = int(given.get("per_pass", 10))


def _column(key) -> tuple[str, object]:
    return ("tag", key) if isinstance(key, str) else ("article_id", key)


def rows_of(conn, stage: str, key) -> list[tuple]:
    column, value = _column(key)
    return conn.execute(f"SELECT attempt, status, reason, created_at FROM eye_recovery WHERE stage = ? AND {column} = ? ORDER BY id",
                        (stage, value)).fetchall()


def used(rows: list[tuple]) -> int:
    return sum(r[1] == "started" for r in rows) - sum(r[1] == "not_sent" for r in rows)


def _insert(conn, run_id, stage: str, key, attempt: int, status: str, reason: str | None = None) -> None:
    column, value = _column(key)
    conn.execute(f"INSERT INTO eye_recovery (run_id, stage, {column}, attempt, status, reason, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (run_id, stage, value, attempt, status, reason, clock.utc_iso()))


class Book:
    """The retries of one pass: who is due, claiming a try, and what became of it."""

    def __init__(self, conn, run_id=None, limits: Limits | None = None):
        self.conn, self.run_id = conn, run_id
        self.limits = limits or Limits()

    def _state(self, rows: list[tuple]) -> str:
        """'ended' | 'used_up' | 'too_soon' | 'due'"""
        if any(r[1] in ENDED for r in rows):
            return "ended"
        if used(rows) >= self.limits.max_attempts:
            return "used_up"
        tries = [r for r in rows if r[1] == "started"]
        if tries and used(rows) and clock.now_utc() - clock.parse_utc(tries[-1][3]) < self.limits.gap:
            return "too_soon"
        return "due"

    def due(self, stage: str, keys: list) -> list:
        """Of these unfinished items, those to try now: fewest tries first, else in the order given. An item found with no try
        left (its last one was interrupted) is marked exhausted here."""
        if self.limits.max_attempts <= 0:
            return []
        out = []
        for position, key in enumerate(keys):
            rows = rows_of(self.conn, stage, key)
            state = self._state(rows)
            if state == "used_up":
                last = rows[-1]
                _insert(self.conn, self.run_id, stage, key, used(rows), "exhausted", last[2] if last[1] == "failed" else "interrupted")
                self.conn.commit()
            elif state == "due":
                out.append((used(rows), position, key))
        return [key for _, _, key in sorted(out, key=lambda item: item[:2])]

    def claim(self, stage: str, key) -> int | None:
        """Use up one try and commit it, before anything is asked. None = no longer due (another process was first)."""
        self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")          # the count and the new row under one write lock
        rows = rows_of(self.conn, stage, key)
        if self._state(rows) != "due":
            self.conn.rollback()
            return None
        attempt = used(rows) + 1
        _insert(self.conn, self.run_id, stage, key, attempt, "started")
        self.conn.commit()
        return attempt

    def finish(self, stage: str, key, attempt: int, status: str, reason: str | None = None) -> bool:
        """What became of a claimed try. No commit: part of the caller's write. Returns whether another try is left."""
        _insert(self.conn, self.run_id, stage, key, attempt, status, reason)
        if status == "not_sent":
            return True
        left = status == "failed" and attempt < self.limits.max_attempts
        if status == "failed" and not left:
            _insert(self.conn, self.run_id, stage, key, attempt, "exhausted", reason)
        return left

    def first_try_left(self) -> bool:
        """Whether something that has just failed for the first time will be tried again."""
        return self.limits.max_attempts > 0


def last_id(conn) -> int:
    return conn.execute("SELECT coalesce(max(id), 0) FROM eye_recovery").fetchone()[0]


def exhausted_since(conn, mark: int) -> dict:
    """stage → how many items ran out of tries since `mark`."""
    return dict(conn.execute("SELECT stage, count(*) FROM eye_recovery WHERE id > ? AND status = 'exhausted' GROUP BY stage", (mark,)))


# --- which AI and Inbox items did not finish ------------------------------------------------------------------------------

def unfinished(conn, stage: str, run_id=None) -> tuple[set, set]:
    """(to retry, hands off) by article id or tag. To retry: recorded as failed, or started and never finished. Hands off: a
    pass that may still be running is at it, or one killed so recently that it cannot be told apart; neither new nor a retry.
    A refusal before anything was sent is not a failure of the item."""
    limit = clock.utc_iso(clock.now_utc() - runlog.ABANDONED_AFTER)
    alive = {r[0] for r in conn.execute("SELECT id FROM runs WHERE status = 'running' AND started_at >= ?", (limit,))} - {run_id}
    latest, failed = {}, set()
    for article_id, tag, status, reason, run in conn.execute(
            "SELECT article_id, tag, status, reason, run_id FROM eye_processing"
            " WHERE stage = ? AND (article_id IS NOT NULL OR tag IS NOT NULL) ORDER BY id", (stage,)):
        key = tag if article_id is None else article_id
        latest[key] = (status, reason, run)
        if status == "failed" and reason != NOTHING_SENT:
            failed.add(key)
    retry, busy = set(), set()
    for key, (status, reason, run) in latest.items():
        if status in ("succeeded", "succeeded_empty"):
            continue
        in_hand = status == "started" or (stage == "inbox" and status == "pending")
        if in_hand and run is not None and run in alive:
            busy.add(key)
        elif in_hand or key in failed:
            retry.add(key)
    return retry, busy


NO_TEXT = "coalesce(length(trim(a.full_text, char(9, 10, 13, 32))), 0) = 0"


def redeliver(book: Book, skip: set, in_inbox) -> list[tuple[dict, int]]:
    """The summaries that never reached the Inbox file, claimed for one more try: (the line, its try). One that `in_inbox` finds
    in a file is recorded as delivered and not written again; one that cannot be checked waits. `skip`: this pass's own lines."""
    conn = book.conn
    open_ids = unfinished(conn, "inbox", book.run_id)[0] - skip
    waiting = {}
    for article_id in sorted(open_ids, reverse=True):
        row = conn.execute("SELECT site, title, sentence, url, created_at FROM articles WHERE id = ? AND sentence != ''",
                           (article_id,)).fetchone()
        if row is None:
            continue
        try:
            there = in_inbox(row[3], row[4])
        except OSError:
            continue                                    # not knowing must never lead to a second line
        if there:
            _insert(conn, book.run_id, "inbox", article_id, used(rows_of(conn, "inbox", article_id)), "succeeded", "already_in_file")
            scanlog.processing(conn, book.run_id, "inbox", "succeeded", article_id=article_id, reason="already_in_file")
            continue
        waiting[article_id] = {"site": row[0], "title": row[1], "sentence": row[2], "url": row[3], "article_id": article_id}
    out = []
    for article_id in book.due("inbox", list(waiting))[:book.limits.per_pass]:
        attempt = book.claim("inbox", article_id)
        if attempt is not None:
            out.append((waiting[article_id], attempt))
    return out


# --- cut and empty articles -----------------------------------------------------------------------------------------------

def incomplete(conn, scan_ids=()) -> list[dict]:
    """Stored articles that step 20 recorded as cut or empty and that still have no full text, newest first. `scan_ids`: this
    pass's own scans, whose pages are not taken up again in the same pass."""
    skip = f" AND i.scan_id NOT IN ({','.join('?' * len(scan_ids))})" if scan_ids else ""
    cursor = conn.execute(
        "SELECT a.id, a.site, a.url, a.text_missing, i.recorded_at FROM articles a JOIN eye_items i ON i.id ="
        " (SELECT min(id) FROM eye_items WHERE article_id = a.id AND result IN ('text_missing', 'empty'))"
        f" WHERE (a.text_missing = 1 OR {NO_TEXT}){skip} ORDER BY a.id DESC", list(scan_ids))
    return [{"id": r[0], "site": r[1], "url": r[2], "cut": bool(r[3]), "since": r[4]} for r in cursor.fetchall()]


def access_since(conn, site: str) -> str | None:
    """When this site last gave a full page (a new one, or a recovered one): the evidence that the login works."""
    return conn.execute(
        "SELECT max(t) FROM (SELECT i.recorded_at AS t FROM eye_items i JOIN eye_scans s ON s.id = i.scan_id"
        " WHERE s.site = ? AND i.result = 'read'"
        " UNION ALL SELECT r.created_at FROM eye_recovery r JOIN articles a ON a.id = r.article_id"
        " WHERE a.site = ? AND r.stage = 'text' AND r.status = 'succeeded')", (site, site)).fetchone()[0]


def access_lost(conn, site: str) -> str | None:
    """When this site last answered with the paywall: a new post cut, or an article read again and still cut."""
    return conn.execute(
        "SELECT max(t) FROM (SELECT i.recorded_at AS t FROM eye_items i JOIN eye_scans s ON s.id = i.scan_id"
        " WHERE s.site = ? AND i.result = 'text_missing'"
        " UNION ALL SELECT r.created_at FROM eye_recovery r JOIN articles a ON a.id = r.article_id"
        " WHERE a.site = ? AND r.stage = 'text' AND r.status = 'failed' AND r.reason = 'still_cut')", (site, site)).fetchone()[0]


def waits_for_access(conn, article: dict) -> bool:
    """Whether asking for this article now would be knocking on a locked door; a waiting article uses up no try.

    While the site's latest paywall answer is not older than its latest full page, nothing of that site is asked again. An article
    that has met the paywall (stored cut, or empty and cut when read again) also needs a full page newer than its own last try."""
    seen, lost = access_since(conn, article["site"]), access_lost(conn, article["site"])
    if lost is not None and (seen is None or seen <= lost):
        return True
    tries = rows_of(conn, "text", article["id"])
    if not article["cut"] and not any(r[2] == "still_cut" for r in tries):
        return False
    return seen is None or seen <= max([article["since"], *(r[3] for r in tries if r[1] == "started")])


class Blocked(RuntimeError):
    def __init__(self, site: str, error: Exception):
        super().__init__(str(error))
        self.site = site


def restore(conn, run_id, article: dict, post, *, companies_on: bool) -> None:
    """The full text takes the place of the cut one; what was there is kept, and the article starts waiting for its summary and
    companies. No commit: written in the same transaction as the attempt's outcome."""
    conn.execute(
        "INSERT OR IGNORE INTO eye_originals (article_id, title, published_at, tags, full_text, text_missing, run_id, saved_at)"
        " SELECT id, title, published_at, tags, full_text, text_missing, ?, ? FROM articles WHERE id = ?",
        (run_id, clock.utc_iso(), article["id"]))
    conn.execute("UPDATE articles SET full_text = ?, text_missing = 0 WHERE id = ?", (post.text, article["id"]))
    scanlog.processing(conn, run_id, "summary", "pending", article_id=article["id"], commit=False)
    if companies_on:
        scanlog.processing(conn, run_id, "companies", "pending", article_id=article["id"], commit=False)


def read_again(book: Book, sites: dict, cookies: dict, fetch, pacer, *, room: int, scan_ids, companies_on: bool) -> int:
    """Ask again for cut and empty articles, at most `room` pages. Any sign that a site is not right (cut, no body, an error)
    ends its turn for this pass. Returns how many were recovered. Raises `Blocked`: the caller stops the pass."""
    conn = book.conn
    waiting = {a["id"]: a for a in incomplete(conn, scan_ids)
               if a["site"] in sites and cookies.get(a["site"]) and not waits_for_access(conn, a)}
    asked, recovered, stopped = 0, 0, set()
    for article_id in book.due("text", list(waiting)):
        article = waiting[article_id]
        key = article["site"]
        if asked >= min(room, book.limits.per_pass):
            break
        if key in stopped:
            continue
        attempt = book.claim("text", article_id)
        if attempt is None:
            continue
        asked += 1
        pacer.wait()

        def done(status: str, reason: str | None = None) -> None:
            book.finish("text", article_id, attempt, status, reason)
            conn.commit()

        try:
            answer = fetch(article["url"], cookie=cookies[key])
        except http.Blocked as error:
            done("failed", "blocked")
            raise Blocked(key, error) from None
        except http.FetchError:
            done("failed", "fetch_error")
            stopped.add(key)
            continue
        if answer.status in (404, 410):
            done("closed", "gone")
            continue
        if answer.status != 200:
            done("failed", "http_error")
            stopped.add(key)
            continue
        try:
            post = parse_post(answer.text, sites[key])
            glossary = is_glossary(post, sites[key])
        except Exception:  # noqa: BLE001 — one page the parser cannot take must not end the pass
            done("failed", "parse_error")
            stopped.add(key)
            continue
        if glossary:
            done("closed", "glossary")
        elif post.text_missing:
            done("failed", "still_cut" if post.gated else "body_not_found")
            stopped.add(key)
        elif not post.text.strip():
            done("failed", "still_empty")
        else:
            restore(conn, book.run_id, article, post, companies_on=companies_on)
            done("succeeded")
            recovered += 1
    return recovered
