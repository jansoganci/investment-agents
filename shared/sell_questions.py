"""An unanswered sell suggestion (roadmap 10.6, D3; rule 57): asked every Wednesday until I answer.

    uv run python -m shared.sell_questions --backfill      once, on the Air: questions for the suggestions made before D3

A sell suggestion from agent 3 that passed its audits (status `sent`) on a stock I hold opens a question. It stays at the top of
the Wednesday message until I answer:
    sold                          the position reaches 0 (a partial sale keeps the question open)
    keep KO 6 <reason>            "not selling, because …": a dated note on the card; the question comes back in 6 months

A question also closes by itself when a later analysis no longer shows its trigger (the grade is back, the thesis is intact).
A suggestion the auditor held back is not asked (it is not advice until it is checked). One question per stock at a time.
"""

from __future__ import annotations

import calendar
import sys
from datetime import date

from shared import clock

MONTHS = (1, 24)                                   # the "ask again in N months" range (my decision, 2026-12-13)
LIVE = ("open", "kept")                            # a question that is not closed


def add_months(day: str, months: int) -> str:
    d = date.fromisoformat(day)
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1])).isoformat()


def still_holds(trigger: str, grade: str | None, thesis_status: str | None) -> bool:
    """False only when the newest analysis clearly shows the trigger is gone; an unknown value keeps the question."""
    if trigger == "grade_weak":
        return grade not in ("solid", "mid")
    if trigger == "mid_after_solid":
        return grade != "solid"
    if trigger == "thesis_broken":
        return thesis_status != "intact"
    return True


def live(conn, stock_id: int) -> dict | None:
    cur = conn.execute("SELECT * FROM sell_questions WHERE stock_id = ? AND status IN ('open', 'kept') ORDER BY id DESC LIMIT 1",
                       (stock_id,))
    row = cur.fetchone()
    return dict(zip([d[0] for d in cur.description], row)) if row else None


def _close(conn, qid: int, day: str, why: str, command_id: int | None = None) -> None:
    conn.execute("UPDATE sell_questions SET status = 'closed', closed_on = ?, closed_why = ?, close_command = ? WHERE id = ?",
                 (day, why, command_id, qid))


def _open(conn, stock_id: int, trigger: str, day: str, entry_id: int | None) -> int:
    cur = conn.execute("INSERT INTO sell_questions (stock_id, trigger, opened, card_entry_id, status, created_at) "
                       "VALUES (?, ?, ?, ?, 'open', ?)", (stock_id, trigger, day, entry_id, clock.utc_iso()))
    return cur.lastrowid


def after_analysis(conn, stock_id: int, day: str, entry_id: int | None, in_portfolio: bool, grade: str | None,
                   thesis_status: str | None, sell: dict | None) -> str | None:
    """Called by agent 3 right after it writes a fundamental entry. Returns a line for the analysis message, or None."""
    current = live(conn, stock_id)
    if current and not still_holds(current["trigger"], grade, thesis_status):
        _close(conn, current["id"], day, "trigger_gone")
        current = None
        note = "The sell question is closed: its trigger is gone in this analysis."
    else:
        note = None
    if sell and sell.get("status") == "sent" and in_portfolio:
        if current and current["trigger"] == sell["trigger"]:
            return note
        if current:
            _close(conn, current["id"], day, "replaced")
        _open(conn, stock_id, sell["trigger"], day, entry_id)
        return "This sell suggestion is asked every Wednesday until you answer: sold, or keep <TICKER> <months> <reason>."
    return note


def after_position_change(conn, stock_id: int, now_held: bool, command_id: int, undone: int | None = None) -> None:
    """The ledger moved: at 0 the question closes as sold; the undo of that sale opens it again."""
    if not now_held:
        current = live(conn, stock_id)
        if current:
            _close(conn, current["id"], clock.today_local(), "sold", command_id)
    elif undone is not None:
        conn.execute("UPDATE sell_questions SET status = CASE WHEN keep_reason IS NULL THEN 'open' ELSE 'kept' END, "
                     "closed_on = NULL, closed_why = NULL, close_command = NULL "
                     "WHERE stock_id = ? AND closed_why = 'sold' AND close_command = ?", (stock_id, undone))


def waiting(conn, day: str) -> list[dict]:
    """The questions the Wednesday message asks on `day`: open ones, and kept ones whose date has come. Held, not archived."""
    cur = conn.execute(
        "SELECT q.*, s.ticker FROM sell_questions q JOIN stocks s ON s.id = q.stock_id "
        "WHERE s.in_portfolio = 'yes' AND s.status != 'archived' "
        "AND (q.status = 'open' OR (q.status = 'kept' AND q.ask_again <= ?)) ORDER BY q.opened, s.ticker", (day,))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


# --- the one-time backfill ----------------------------------------------------------------------------------------------

def backfill(conn, day: str | None = None) -> list[str]:
    """For every stock I hold with no live question: the newest card entry with a sent sell suggestion, if its trigger still holds
    against the newest analysis. Reads the card (the suggestion was never stored in the database before D3). Safe to run twice."""
    from agents.analysis import card
    from shared import drive

    day = day or clock.today_local()
    out = []
    for sid, ticker, grade in conn.execute("SELECT id, ticker, grade FROM stocks WHERE in_portfolio = 'yes' AND status != 'archived' "
                                           "ORDER BY ticker").fetchall():
        if live(conn, sid):
            out.append(f"{ticker}: a question is already open; nothing to do")
            continue
        path = drive.find_card(ticker)
        if path is None or not path.exists():
            out.append(f"{ticker}: no card; nothing to do")
            continue
        found = None
        for e in reversed([e for e in card.entries(path.read_text(encoding="utf-8")) if e["record"] == "fundamental"]):
            s = card._yaml_of(e["body"]).get("sell_suggestion") or {}
            if s.get("status") == "sent":
                found = (e["date"], s.get("trigger"))
                break
        if not found:
            out.append(f"{ticker}: no sell suggestion on its card")
            continue
        opened, trig = found
        status = conn.execute("SELECT CASE WHEN moat_status IS NULL THEN thesis_status END FROM card_entries "
                              "WHERE stock_id = ? AND (thesis_stage='new' OR thesis_status IS NOT NULL) "
                              "ORDER BY id DESC LIMIT 1", (sid,)).fetchone()
        if not still_holds(trig, grade, status[0] if status else None):
            out.append(f"{ticker}: sell suggestion of {opened} ({trig}), but its trigger is gone now; not asked")
            continue
        entry = conn.execute("SELECT id FROM card_entries WHERE stock_id = ? AND record = 'fundamental' AND date = ? "
                             "ORDER BY id DESC LIMIT 1", (sid, opened)).fetchone()
        _open(conn, sid, trig, opened, entry[0] if entry else None)
        out.append(f"{ticker}: question opened for the sell suggestion of {opened} ({trig})")
    return out


def main(argv: list[str] | None = None) -> int:
    from shared import db as dbmod

    argv = sys.argv[1:] if argv is None else argv
    if argv != ["--backfill"]:
        print("usage: python -m shared.sell_questions --backfill")
        return 2
    conn = dbmod.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        lines = backfill(conn)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
    print("\n".join(["SELL QUESTIONS · backfill", *(lines or ["no stock is held"])]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
