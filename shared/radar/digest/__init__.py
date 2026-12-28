"""The daily Turkish news digest for Telegram, built from stored data only: no model, no network, no database write.

    python -m shared.radar.digest preview [--date YYYY-MM-DD]   print the message; nothing is recorded
    python -m shared.radar.digest run                           the job: prints the message once per day (delivery.py)

It does not send anything itself: like every job here it prints, and the scheduler delivers. docs/RADAR_DAILY_DIGEST.md."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from shared import clock
from shared.radar.digest import collection, developments, source, topics
from shared.radar.digest.options import Options, load


@dataclass
class Digest:
    window: source.Window
    collection: collection.Collection
    topics: topics.Topics
    findings: developments.Findings
    previous_failed: bool = False          # yesterday's digest was tried and never handed over


def build(conn, day: str, now: datetime | None = None, options: Options | None = None, previous_failed: bool = False) -> Digest:
    """Everything the message says about one digest day, read in one transaction."""
    options = options or load()
    now = now or clock.now_utc()
    window = source.window(day, options.delivery_time, now)
    conn.execute("BEGIN")                  # one picture of the database, even while a pass is writing
    try:
        articles = source.articles(conn, window.start, window.end)
        gathered = collection.collect(conn, window, articles, options)
        topical = topics.overview(conn, window, articles, gathered)
        findings = developments.find(conn, window, articles, options)
    finally:
        conn.rollback()
    return Digest(window, gathered, topical, findings, previous_failed)
