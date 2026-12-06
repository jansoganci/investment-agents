"""The four ways to run the export (EXPORT_PLAN 1.2). Each returns the text to print: None when all is well and there is nothing to say."""

from __future__ import annotations

from datetime import datetime

from shared import clock, config
from shared import db as dbmod
from shared.export import allowlist, cards, rows, weeks, write
from shared.export.select import Pick, pick_run


def sources() -> list[str]:
    """The Eye's sites minus `eye.skip_sites` (owner decision, 2026-12-05)."""
    from agents.eye.sites import SITES

    skip = set((config.settings().get("eye") or {}).get("skip_sites") or [])
    return [name for name in SITES if name not in skip]


def connect():
    """Read-only, and SQLite itself refuses any table or column outside `allowlist.READS`."""
    conn = dbmod.connect_readonly()
    conn.set_authorizer(allowlist.authorizer)
    return conn


def document(conn, pick: Pick, final: bool, backfilled: bool = False) -> dict:
    src = sources()
    window_from, window_to = pick.window
    data = rows.build(conn, pick.week, pick.run_at, ",".join(src), backfill=backfilled) if pick.status == "ok" else []
    doc = {"schema": 1, "sample": False, "week": pick.week, "status": pick.status, "final": final, "backfilled": backfilled,
           "run_at": pick.run_at, "window_from": window_from, "window_to": window_to, "generated_at": clock.utc_iso(),
           "sources": src, "rows": data}
    allowlist.check(doc)
    return doc


def sunday(now: datetime | None = None) -> str | None:
    """After the Sunday chain: this week's file with final:false, only if this week's chain finished ok. Silent otherwise."""
    now = now or clock.now_utc()
    week = weeks.of(now)
    conn = connect()
    try:
        cards.export(conn, week, final=False, now=now)
        pick = pick_run(conn, week, chain_only=True)
        if pick is None:
            return None
        old = write.read(week)
        if old is not None and (old.get("final") is True or old.get("run_at") == pick.run_at):
            return None
        write.write_week(document(conn, pick, final=False))
    finally:
        conn.close()
    return None


def final(now: datetime | None = None) -> str | None:
    """Monday 00:05: the week that just ended, final:true (the chain's run, else the week's last ok Counter run)."""
    now = now or clock.now_utc()
    week = weeks.previous(now)
    conn = connect()
    try:
        cards.export(conn, week, final=True, now=now)
        old = write.read(week)
        if old is not None and old.get("final") is True:
            return None
        write.write_week(document(conn, pick_run(conn, week), final=True))
    finally:
        conn.close()
    return None


def one(week: str, dry: bool = False, now: datetime | None = None) -> str | None:
    """By hand: one week. final:true once the week has ended. Refuses a week that is already final."""
    now = now or clock.now_utc()
    weeks.parse(week)
    if weeks.monday(week) > clock.local(now).date():
        return f"EXPORT · {week} has not started yet."
    conn = connect()
    try:
        old = write.read(week)
        if old is not None and old.get("final") is True and not dry:
            return f"EXPORT · {week} is already final; it is never written again."
        doc = document(conn, pick_run(conn, week), final=weeks.ended(week, now))
        card_doc = cards.build(conn, week, final=False, now=now) if week == weeks.of(now) else None   # cards = today's state
    finally:
        conn.close()
    if dry:
        return _summary([doc], dry=True)
    write.write_week(doc)
    if card_doc is not None:
        cards.write(card_doc)
    return None


def cards_only(dry: bool = False, now: datetime | None = None) -> str | None:
    """By hand: this week's card file (final:false) and latest.json alone."""
    now = now or clock.now_utc()
    conn = connect()
    try:
        doc = cards.build(conn, weeks.of(now), final=False, now=now)
    finally:
        conn.close()
    if dry:
        return f"EXPORT · dry run (nothing written): {len(doc['cards'])} card(s)"
    cards.write(doc)
    return None


def backfill(dry: bool = False, now: datetime | None = None) -> str:
    """Every week from the first ok Counter run to the last ended week; existing files are not touched."""
    now = now or clock.now_utc()
    conn = connect()
    try:
        first = conn.execute("SELECT min(started_at) FROM runs WHERE job = 'counter' AND status = 'ok'").fetchone()[0]
        if first is None:
            return "EXPORT · backfill: the Counter has never run; nothing to write."
        last = weeks.previous(now)
        start = weeks.of(clock.parse_utc(first))
        if weeks.monday(start) > weeks.monday(last):
            return "EXPORT · backfill: no ended week yet."
        existing, existing_cards = set(write.written_weeks()), set(cards.written_weeks())
        span = weeks.span(start, last)
        docs = [document(conn, pick_run(conn, w), final=True, backfilled=True) for w in span if w not in existing]
        card_docs = [cards.build(conn, w, final=True, backfilled=True, now=now) for w in span if w not in existing_cards]
    finally:
        conn.close()
    if not dry:
        for doc in docs:
            write.write_week(doc)
        for doc in card_docs:
            cards.write(doc)
    text = _summary(docs, dry)
    if card_docs:
        text += f"\nCard files: {len(card_docs)} week(s) ({card_docs[0]['week']}…{card_docs[-1]['week']}), from the card entries"
    return text


def _summary(docs: list[dict], dry: bool) -> str:
    head = "EXPORT · dry run (nothing written)" if dry else f"EXPORT · {len(docs)} week file(s) written to {write.folder()}"
    if not docs:
        return head + "\nNothing to write: every week already has its file."
    lines = [head]
    for d in docs:
        lines.append(f"{d['week']}: {d['status']}, {len(d['rows'])} row(s), final={str(d['final']).lower()}, run {clock.show(d['run_at'])}")
    return "\n".join(lines)
