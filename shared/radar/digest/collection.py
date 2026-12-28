"""Did the system work: scans, new articles, processing, synchronization and stale data.

The rule of the Eye's report applies (agents/eye/report.py): what was not recorded is unknown, never 0 and never guessed. Which
pass may count for which slot is that module's `coverage`, asked here one source at a time."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta

from agents.eye import report as eye
from agents.eye.sites import SITES
from shared import clock, config
from shared.radar.digest.source import cutoff_of, moment

OLD_POST = timedelta(hours=72)              # a post published this long before the window ends is old news
QUIET = timedelta(hours=24)                 # no new article for this long, though scans ran, is worth a line
SYNC_STALE = timedelta(hours=14)            # the same age at which the page warns (docs/RADAR_READ_API.md)
PRICE_OLD_DAYS = 4


@dataclass
class Collection:
    expected: int = 0                       # due (source, slot) pairs
    slots: Counter = field(default_factory=Counter)     # complete | partial | failed | not_attempted | in_progress |
                                                        # interrupted | missing | unknown → pairs
    passes: Counter = field(default_factory=Counter)    # the same states over every recorded scan of the day, labelled or not
    unlabelled: int = 0
    reasons: list = field(default_factory=list)         # (source name, state, reason code) of scans that were not complete
    disabled: tuple = ()
    new: int = 0
    by_source: dict = field(default_factory=dict)
    cut: int = 0
    old: int = 0
    undated: int = 0
    quiet_hours: int | None = None          # hours since the newest article, when more than QUIET
    processing: Counter = field(default_factory=Counter)    # (stage, failed | pending) → new articles
    failed_runs: Counter = field(default_factory=Counter)   # job → runs that ended in error
    enrich_on: bool = False
    analysable: int = 0                     # new articles with their text
    analysed: int = 0
    analysis_failed: int = 0
    ai_paused_until: str | None = None
    sync_on: bool = False
    synced_at: str | None = None
    sync_stale: bool = False

    @property
    def confirmed(self) -> int:
        return self.slots["complete"]

    @property
    def read_something(self) -> bool:
        return bool(self.passes["complete"] or self.passes["partial"])

    @property
    def problems(self) -> bool:
        bad = ("partial", "failed", "not_attempted", "interrupted", "missing")
        return bool(any(self.slots[s] or self.passes[s] for s in bad) or self.failed_runs or self.analysis_failed
                    or any(state == "failed" for _, state in self.processing) or self.sync_stale)

    @property
    def verdict(self) -> str:
        """down | partial | unverified | ok | unknown"""
        if not self.read_something and not self.new:
            return "down" if self.passes or self.slots["missing"] else "unknown"
        if self.problems:
            return "partial"
        if self.slots["unknown"] or not self.expected:
            return "unverified"
        return "ok"

    @property
    def complete_picture(self) -> bool:
        """Is today's count of articles comparable: nothing known to be missing from it."""
        return self.read_something and not any(self.passes[s] or self.slots[s]
                                               for s in ("partial", "failed", "interrupted", "not_attempted", "missing"))


def _scans(conn, window, out: Collection) -> None:
    first_record = conn.execute("SELECT min(created_at) FROM eye_scans").fetchone()[0]
    disabled = set((config.settings().get("eye") or {}).get("skip_sites") or [])
    out.disabled = tuple(SITES[k].name for k in SITES if k in disabled)
    enabled = [k for k in SITES if k not in disabled]
    scans = eye.scans_between(conn, window.day, window.day)
    scans = [s for s in scans if clock.parse_utc(s["created_at"]) <= window.end]
    alive = eye.alive_runs(conn, window.end)
    for scan in scans:
        state = eye.state_of(scan, alive)
        out.passes[state] += 1
        if state not in ("complete", "in_progress"):
            out.reasons.append((eye.site_name(scan["site"]), state, scan["reason"]))
    out.unlabelled = sum(s["triggered_by"] != "scheduled" for s in scans)

    loose = {}
    for site, stamp, slot in conn.execute("SELECT site, created_at, intended_slot FROM eye_scans "
                                          "WHERE triggered_by != 'scheduled' OR intended_date IS NULL"):
        loose.setdefault(site, []).append((eye.when(stamp), slot))
    since = eye.when(first_record).replace(second=0, microsecond=0) if first_record else window.end + timedelta(days=1)
    for site in enabled:
        mine = [s for s in scans if s["site"] == site]
        found = eye.coverage(window.day, [[s] for s in mine], window.end, clock.local(since), loose.get(site, []))
        due = found["due"]
        if not first_record:                # nothing was ever recorded: every past slot is unknown, not missing
            due = [s for s in found["slots"] if _slot_passed(window, s)]
            out.expected += len(due)
            out.slots["unknown"] += len(due)
            continue
        out.expected += len(due)
        for slot in due:
            if slot in found["confirmed"]:
                states = [eye.state_of(s, alive) for s in mine
                          if s["triggered_by"] == "scheduled" and s["intended_date"] == window.day and s["intended_slot"] == slot]
                out.slots["complete" if "complete" in states else states[-1]] += 1
            else:
                out.slots["missing" if slot in found["missing"] else "unknown"] += 1


def _slot_passed(window, slot: str) -> bool:
    return cutoff_of(window.day, slot) <= window.end


def _processing(conn, window, articles, out: Collection) -> None:
    states = eye.latest_states(conn, eye.alive_runs(conn, window.end))
    for article in articles:
        row = {"id": article.id, "sentence": article.sentence, "companies": json.dumps(list(article.companies))}
        for stage in ("summary", "companies"):
            state = eye.article_state(states, stage, row)
            if state in ("failed", "pending"):
                out.processing[(stage, state)] += 1
    for job, started in conn.execute("SELECT job, started_at FROM runs WHERE status = 'error' AND job IN "
                                     "('eye', 'radar-enrich', 'radar-sync')"):
        if window.holds(started):
            out.failed_runs[job] += 1


def _enrichment(conn, window, articles, out: Collection) -> None:
    out.enrich_on = bool(((config.settings().get("radar") or {}).get("enrich") or {}).get("enabled"))
    newest: dict = {}
    answered: set = set()
    for article_id, status, created in conn.execute("SELECT article_id, status, created_at FROM radar_enrichments ORDER BY id"):
        if clock.parse_utc(created) <= window.end:
            newest[article_id] = status
            if status == "ok":
                answered.add(article_id)
    ids = {a.id for a in articles if not a.text_missing}
    out.analysable = len(ids)
    out.analysed = len(ids & answered)
    out.analysis_failed = sum(newest.get(i) in ("failed", "interrupted") for i in ids - answered)
    for resume, created in conn.execute("SELECT resume_at, created_at FROM radar_ai_pauses"):
        if clock.parse_utc(created) <= window.end < clock.parse_utc(resume):
            out.ai_paused_until = max(out.ai_paused_until or resume, resume)


def _sync(conn, window, out: Collection) -> None:
    out.sync_on = bool(((config.settings().get("radar") or {}).get("sync") or {}).get("enabled"))
    done = [ended for ended, in conn.execute("SELECT ended_at FROM runs WHERE job = 'radar-sync' AND status = 'ok'")
            if ended and clock.parse_utc(ended) <= window.end]
    out.synced_at = max(done, default=None)
    out.sync_stale = out.sync_on and (out.synced_at is None or window.end - clock.parse_utc(out.synced_at) > SYNC_STALE)


def collect(conn, window, articles, options) -> Collection:
    out = Collection()
    _scans(conn, window, out)
    out.new = len(articles)
    out.by_source = dict(sorted(Counter(eye.site_name(a.site) for a in articles).items()))
    out.cut = sum(a.text_missing for a in articles)
    out.undated = sum(moment(a.published_at) is None for a in articles)
    out.old = sum(bool(moment(a.published_at)) and window.end - moment(a.published_at) > OLD_POST for a in articles)
    newest = conn.execute("SELECT max(created_at) FROM articles WHERE created_at <= ?", (clock.utc_iso(window.end),)).fetchone()[0]
    if newest and window.end - clock.parse_utc(newest) > QUIET:
        out.quiet_hours = int((window.end - clock.parse_utc(newest)).total_seconds() // 3600)
    _processing(conn, window, articles, out)
    _enrichment(conn, window, articles, out)
    _sync(conn, window, out)
    return out
