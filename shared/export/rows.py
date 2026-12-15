"""A `counts` row → a contract row (EXPORT_PLAN 4.1)."""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from shared.export import weeks

TICKER_RE = re.compile(r"^[A-Z0-9.\-]{1,12}$")


def _exchanges(conn) -> tuple[dict, dict]:
    """(by maps_to, by tag text) → the most frequent exchange among confirmed tags."""
    by_maps, by_tag = defaultdict(Counter), {}
    for tag, maps_to, exchange in conn.execute(
            "SELECT tag, maps_to, exchange FROM tags WHERE status = 'confirmed' AND exchange IS NOT NULL AND exchange != ''"):
        if maps_to:
            by_maps[maps_to.upper()][exchange] += 1
        by_tag[tag] = exchange
    return {k: sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] for k, c in by_maps.items()}, by_tag


def _stock(conn, ticker: str):
    """(id, grade, status) of the stock row for a ticker; None when there is none or the ticker is not unique."""
    found = conn.execute("SELECT id, grade, desk_status FROM stocks WHERE upper(ticker) = ?", (ticker.upper(),)).fetchall()
    if len(found) > 1:
        found = [r for r in found if r[2] != "archived"]
    return found[0] if len(found) == 1 else None


def _grade_at(conn, stock_id: int, week: str) -> str | None:
    row = conn.execute("SELECT grade FROM card_entries WHERE stock_id = ? AND grade IS NOT NULL AND date <= ? "
                       "ORDER BY date DESC, id DESC LIMIT 1", (stock_id, weeks.sunday(week).isoformat())).fetchone()
    return row[0] if row else None


def build(conn, week: str, run_at: str, source: str, backfill: bool = False) -> list[dict]:
    by_maps, by_tag = _exchanges(conn)
    out = []
    for kind, key, label, posts, rank, card in conn.execute(
            "SELECT kind, key, label, posts_7d, rank, has_card FROM counts WHERE run_at = ? ORDER BY id", (run_at,)):
        ticker = exchange = grade = status = None
        if kind == "stock" or kind == "non_us" and TICKER_RE.match(key):
            ticker = key
        if kind in ("stock", "non_us"):
            exchange = by_maps.get(key.upper()) or by_tag.get(key)
        if kind == "stock" and card:
            found = _stock(conn, key)
            if found is not None:
                stock_id, grade, status = found
                if backfill:
                    grade, status = _grade_at(conn, stock_id, week), None
        out.append({"kind": kind, "key": key, "ticker": ticker, "exchange": exchange, "label": label, "posts_7d": int(posts),
                    "rank": rank, "has_card": bool(card), "grade": grade, "status": status, "source": source})
    return out
