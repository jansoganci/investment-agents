"""One digest per day and target, however often the job runs.

This program does not talk to Telegram: `send` is whatever hands the text over (printing, for the scheduler). The ledger is an
append-only file beside the database; rows: rendered (the exact text), sending, sent, failed, confirmed, and error (the
job could not build the message; told once a day).

    A digest that was handed over is never sent again, unless the transport says it failed (`mark --failed`).
    A retry sends the stored text, not a new one, at most `max_attempts` times and only until `retry_hours` after its time.
    A run that died between `sending` and `sent` is tried again after `STUCK`: then a duplicate is possible, and preferred
    to a lost digest."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from shared import clock, config
from shared.radar import lock
from shared.radar.digest.source import cutoff_of

LEDGER, LOCK = "radar-digest.jsonl", "radar-digest.lock"
STUCK = timedelta(minutes=10)


def ledger_path() -> Path:
    return config.db_path().with_name(LEDGER)


@dataclass
class State:
    text: str | None = None
    last: str | None = None             # sending | sent | failed | confirmed
    last_at: str | None = None
    attempts: int = 0
    error_told: bool = False

    @property
    def delivered(self) -> bool:
        return self.last in ("sent", "confirmed")


def state(day: str, target: str) -> State:
    out = State()
    try:
        lines = ledger_path().read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return out
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue                    # a line cut by a crash
        if row.get("day") != day or row.get("target") != target:
            continue
        if row["event"] == "rendered":
            out.text = row["text"]
            continue
        if row["event"] == "error":
            out.error_told = True
            continue
        out.attempts += row["event"] == "sending"
        out.last, out.last_at = row["event"], row["at"]
    return out


def record(day: str, target: str, event: str, now: datetime, **more) -> None:
    row = {"day": day, "target": target, "event": event, "at": clock.utc_iso(now), **more}
    path = ledger_path()
    data = json.dumps(row, ensure_ascii=False) + "\n"
    with open(path, "a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell():               # a line cut by a crash must not swallow this one
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                data = "\n" + data
        handle.write(data.encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())


def due_day(now: datetime, target: str, options) -> str | None:
    """The digest day a scheduled run has work for, or None."""
    today = clock.today_local(now)
    if now >= cutoff_of(today, options.delivery_time):
        return today
    yesterday = (datetime.fromisoformat(today).date() - timedelta(days=1)).isoformat()
    found = state(yesterday, target)    # only a delivery that was tried: a first run never digs up the day before
    if found.attempts and not found.delivered and now <= cutoff_of(yesterday, options.delivery_time) + timedelta(
            hours=options.retry_hours):
        return yesterday
    return None


def previous_failed(day: str, target: str) -> bool:
    before = (datetime.fromisoformat(day).date() - timedelta(days=1)).isoformat()
    found = state(before, target)
    return bool(found.attempts) and not found.delivered


def deliver(day: str, target: str, build_text, send, now: datetime, options) -> str:
    """sent | duplicate | busy | gave_up | expired | failed. `build_text()` is called only for a day with no stored text."""
    with lock.single_run(LOCK) as ours:
        if not ours:
            return "busy"
        found = state(day, target)
        if found.delivered:
            return "duplicate"
        if found.last == "sending" and now - clock.parse_utc(found.last_at) < STUCK:
            return "busy"
        if now > cutoff_of(day, options.delivery_time) + timedelta(hours=options.retry_hours):
            return "expired"
        if found.attempts >= options.max_attempts:
            return "gave_up"
        text = found.text
        if text is None:
            text = build_text()
            record(day, target, "rendered", now, text=text, sha256=hashlib.sha256(text.encode("utf-8")).hexdigest())
        record(day, target, "sending", now)
        try:
            send(text)
        except Exception as error:  # noqa: BLE001 — the reason is kept by name; its text may hold a token
            record(day, target, "failed", now, reason=type(error).__name__)
            return "failed"
        record(day, target, "sent", now)
        return "sent"


def tell_error(day: str, target: str, now: datetime) -> bool:
    """True the first time a day's digest job fails: one error message a day, however often the job is run again."""
    if state(day, target).error_told:
        return False
    record(day, target, "error", now)
    return True


def mark(day: str, target: str, delivered: bool, now: datetime) -> bool:
    """The transport's answer about a digest it was given. False when nothing was ever handed over for that day."""
    with lock.single_run(LOCK) as ours:
        if not ours or not state(day, target).attempts:
            return False
        record(day, target, "confirmed" if delivered else "failed", now,
               **({} if delivered else {"reason": "reported_by_transport"}))
        return True
