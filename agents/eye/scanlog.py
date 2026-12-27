"""What each Eye pass did, saved while it happens (docs/DAILY_RADAR_PLAN.md, "P1").

Rules: only fixed reason codes are stored, never error text; a new address is stored once (`eye_urls`) as a hash plus a copy
without its query; what a scan saw as new is one unchangeable set (`eye_candidate_sets`), shared by scans that saw the same;
nothing is ever deleted. The report that reads all this is `report.py`."""

from __future__ import annotations

import hashlib
import struct
import sys
import traceback
import urllib.parse
import zlib
from datetime import datetime, timedelta

from agents.eye import store
from shared import clock, config

EARLY = timedelta(minutes=5)     # a pass may start this much before its declared slot …
LATE = timedelta(hours=6)        # … or this much after it (less than the smallest gap between two slots); else the day is unknown


# --- addresses ------------------------------------------------------------------------------------------------------------

def url_key(url: str) -> str:
    """The identity of an address: the exact address, hashed, so a retry matches without the address being stored again."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def safe_url(url: str) -> str:
    """For people: scheme, host and path only. No user name, no query, no fragment."""
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.hostname or "", parts.path, "", ""))


# --- the set of addresses a scan saw as new -------------------------------------------------------------------------------

def _pack(ids: list[int]) -> bytes:
    steps = [b - a for a, b in zip([0, *ids], ids)]
    return struct.pack(f"<{len(steps)}I", *steps)


def decode_set(data: bytes) -> list[int]:
    raw = zlib.decompress(data)
    total, out = 0, []
    for (step,) in struct.iter_unpack("<I", raw):
        total += step
        out.append(total)
    return out


def _save_set(conn, ids: list[int]) -> int:
    ids = sorted(set(ids))
    packed = _pack(ids)
    digest = hashlib.sha256(packed).hexdigest()
    conn.execute("INSERT OR IGNORE INTO eye_candidate_sets (digest, n, data) VALUES (?, ?, ?)", (digest, len(ids), zlib.compress(packed, 9)))
    return conn.execute("SELECT id FROM eye_candidate_sets WHERE digest = ?", (digest,)).fetchone()[0]


def members(conn, scan_id: int) -> list[int] | None:
    """The `eye_urls` ids this scan saw as new, exactly. None = not recorded (its sitemap was never read)."""
    row = conn.execute("SELECT c.data FROM eye_scans s JOIN eye_candidate_sets c ON c.id = s.candidate_set_id WHERE s.id = ?",
                       (scan_id,)).fetchone()
    return None if row is None else decode_set(row[0])


# --- the slot a scheduled pass was meant for ------------------------------------------------------------------------------

def intended_date(slot: str | None, moment: datetime | None = None) -> str | None:
    """The day of the declared slot, only if the actual start is close enough to it to leave no doubt."""
    if not slot:
        return None
    local = clock.local(moment)
    hour, minute = (int(part) for part in slot.split(":"))
    for offset in (0, -1, 1):
        day = local.date() + timedelta(days=offset)
        planned = datetime(day.year, day.month, day.day, hour, minute, tzinfo=clock.LOCAL)
        if -EARLY <= local - planned < LATE:
            return day.isoformat()
    return None


def configured_slots() -> str | None:
    slots = (config.settings().get("hours") or {}).get("eye") or []
    return ",".join(slots) or None


# --- one pass -------------------------------------------------------------------------------------------------------------

class ScanLog:
    """The scans of one pass. Every enabled source gets its row before anything is asked, so a source never reached is visible."""

    def __init__(self, conn, sites: dict, *, run_id=None, triggered_by: str = "unknown", slot: str | None = None,
                 accept_many: bool = False):
        self.conn = conn
        self.ids: dict[str, int] = {}
        self.holds: dict[str, str] = {}          # why a source's new addresses are deliberately left (guard, no cookie)
        now = clock.utc_iso()
        day = intended_date(slot) if triggered_by == "scheduled" else None
        slot = slot if triggered_by == "scheduled" else None
        for key in sites:
            cursor = conn.execute(
                "INSERT INTO eye_scans (run_id, site, triggered_by, intended_slot, intended_date, configured_slots, accept_many,"
                " created_at, outcome) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'not_attempted')",
                (run_id, key, triggered_by, slot, day, configured_slots(), int(accept_many), now))
            self.ids[key] = cursor.lastrowid
        conn.commit()

    def start(self, key: str) -> None:
        self.conn.execute("UPDATE eye_scans SET outcome = 'running', started_at = ? WHERE id = ?", (clock.utc_iso(), self.ids[key]))
        self.conn.commit()

    def discovery_failed(self, key: str, reason: str, http_status: int | None = None) -> None:
        """The sitemap could not be used: how many posts are new is unknown, and stays NULL."""
        self.conn.execute("UPDATE eye_scans SET outcome = 'failed', reason = ?, http_status = ?, finished_at = ? WHERE id = ?",
                          (reason, http_status, clock.utc_iso(), self.ids[key]))
        self.conn.commit()

    def baseline(self, key: str, urls: list[str], http_status: int) -> None:
        """The first look at a site: every address is recorded as seen and none is a candidate. One transaction."""
        store.add_baseline(self.conn, key, urls, commit=False)
        now = clock.utc_iso()
        self.conn.execute(
            "UPDATE eye_scans SET outcome = 'complete', reason = 'baseline', http_status = ?, sitemap_total = ?, sitemap_unique = ?,"
            " already_seen = 0, candidates = 0, candidate_set_id = ?, baseline_count = ?, finished_at = ? WHERE id = ?",
            (http_status, len(urls), len(set(urls)), _save_set(self.conn, []), len(set(urls)), now, self.ids[key]))
        self.conn.commit()

    def discovered(self, key: str, *, http_status: int, urls: list[str], new: list[str]) -> None:
        """The sitemap was read: register each new address (once, ever) and save which ones this scan saw."""
        scan_id, now = self.ids[key], clock.utc_iso()
        new = list(dict.fromkeys(new))
        self.conn.executemany(
            "INSERT OR IGNORE INTO eye_urls (site, url_key, safe_url, first_scan_id, first_seen_at) VALUES (?, ?, ?, ?, ?)",
            [(key, url_key(u), safe_url(u), scan_id, now) for u in new])
        ids = [self._url_id(key, u) for u in new]
        unique = len(set(urls))
        self.conn.execute(
            "UPDATE eye_scans SET http_status = ?, sitemap_total = ?, sitemap_unique = ?, already_seen = ?, candidates = ?,"
            " candidate_set_id = ? WHERE id = ?",
            (http_status, len(urls), unique, unique - len(new), len(new), _save_set(self.conn, ids), scan_id))
        self.conn.commit()

    def _url_id(self, key: str, url: str) -> int:
        return self.conn.execute("SELECT id FROM eye_urls WHERE site = ? AND url_key = ?", (key, url_key(url))).fetchone()[0]

    def item(self, key: str, url: str, result: str, reason: str | None = None, *, http_status: int | None = None,
             article_id: int | None = None, commit: bool = True) -> None:
        """`commit=False` when the article and the seen address are written in the same transaction."""
        self.conn.execute(
            "INSERT INTO eye_items (scan_id, url_id, article_id, result, reason, http_status, recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (self.ids[key], self._url_id(key, url), article_id, result, reason, http_status, clock.utc_iso()))
        if commit:
            self.conn.commit()

    def skip(self, key: str, urls: list[str]) -> None:
        """`--accept-many`: the older addresses are marked seen without being read. One transaction."""
        store.add_baseline(self.conn, key, urls, commit=False)
        for url in urls:
            self.item(key, url, "skipped", "accept_many", commit=False)
        self.conn.commit()

    def hold(self, key: str, reason: str) -> None:
        self.holds[key] = reason

    def close(self, stopped: str | None = None, culprit: str | None = None) -> None:
        """Give every open scan its outcome. `stopped`: why the pass ended early; `culprit`: the source that caused it."""
        now = clock.utc_iso()
        rows = self.conn.execute(
            f"SELECT id, site, outcome, candidates FROM eye_scans WHERE id IN ({','.join('?' * len(self.ids))}) AND finished_at IS NULL",
            list(self.ids.values())).fetchall() if self.ids else []
        for scan_id, key, outcome, candidates in rows:
            because = stopped if stopped and (culprit in (None, key)) else ("other_source_stopped" if stopped else None)
            if outcome == "not_attempted":
                self.conn.execute("UPDATE eye_scans SET reason = ? WHERE id = ?", (because, scan_id))
                continue
            if candidates is None:                        # stopped while its sitemap was being handled
                self.conn.execute("UPDATE eye_scans SET outcome = 'failed', reason = ?, finished_at = ? WHERE id = ?",
                                  (because or "internal_error", now, scan_id))
                continue
            done, failed = self.conn.execute(
                "SELECT count(*), coalesce(sum(result = 'failed'), 0) FROM eye_items WHERE scan_id = ?", (scan_id,)).fetchone()
            pending = candidates - done
            if not pending and not failed:
                outcome, reason = "complete", None
            else:
                outcome = "partial"
                reason = self.holds.get(key) or because or ("cap" if pending else "item_failures")
            self.conn.execute("UPDATE eye_scans SET outcome = ?, reason = ?, finished_at = ? WHERE id = ?",
                              (outcome, reason, now, scan_id))
        self.conn.commit()

    def close_after_error(self, stopped: str, culprit: str | None) -> None:
        """The same, while another error is on its way up: it must not be replaced by one from here."""
        try:
            self.conn.rollback()
            self.close(stopped, culprit)
        except Exception:  # noqa: BLE001 — the scans stay 'running'; the report shows them as interrupted
            traceback.print_exc(file=sys.stderr)


# --- processing states ----------------------------------------------------------------------------------------------------

def processing(conn, run_id, stage: str, status: str, *, article_id: int | None = None, tag: str | None = None,
               reason: str | None = None, will_retry: bool | None = None, commit: bool = True) -> None:
    conn.execute(
        "INSERT INTO eye_processing (run_id, stage, article_id, tag, status, reason, will_retry, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, stage, article_id, tag, status, reason, None if will_retry is None else int(will_retry), clock.utc_iso()))
    if commit:
        conn.commit()


def stages_not_run(conn, run_id, reason: str) -> None:
    """A pass that never reached the AI stage says so. Called while an error is on its way up, so it must not add another."""
    try:
        for stage in ("summary", "companies", "tags", "inbox"):
            processing(conn, run_id, stage, "not_attempted", reason=reason, commit=False)
        conn.commit()
    except Exception:  # noqa: BLE001 — what was waiting stays 'pending'
        traceback.print_exc(file=sys.stderr)


def last_processing_id(conn) -> int:
    return conn.execute("SELECT coalesce(max(id), 0) FROM eye_processing").fetchone()[0]


def failures_since(conn, mark: int, run_id) -> dict:
    """stage → how many things failed in this pass."""
    return dict(conn.execute("SELECT stage, count(*) FROM eye_processing WHERE id > ? AND run_id IS ? AND status = 'failed' GROUP BY stage",
                             (mark, run_id)).fetchall())


def names_waiting(conn, run_id, names: list[str]) -> None:
    """A tag or company name seen for the first time waits to be classified. No commit: part of the caller's write."""
    for name in dict.fromkeys(names):
        known = conn.execute("SELECT 1 FROM tags WHERE tag = ? UNION ALL SELECT 1 FROM eye_processing WHERE stage = 'tags' AND tag = ?",
                             (name, name)).fetchone()
        if not known:
            processing(conn, run_id, "tags", "pending", tag=name, commit=False)


def new_article(conn, run_id, article_id: int, post, *, companies_on: bool) -> None:
    """What a freshly saved article waits for. No commit: written in the same transaction as the article."""
    full = bool(post.text) and not post.text_missing       # the same test the AI stage uses

    def state(stage: str, status: str, reason: str | None = None) -> None:
        processing(conn, run_id, stage, status, article_id=article_id, reason=reason, commit=False)

    if full:
        state("summary", "pending")
    else:
        state("summary", "not_attempted", "no_full_text")
        state("inbox", "not_attempted", "no_summary")
    if not companies_on:
        state("companies", "not_attempted", "stage_disabled")
    else:
        state("companies", *(("pending",) if full else ("not_attempted", "no_full_text")))
    names_waiting(conn, run_id, post.tags)
