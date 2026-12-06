"""cards/latest.json: one line per stock card, for Decision Desk's "Ajan" page (decision-desk AJAN_PLANI.md, "Veri sözleşmesi").
Overwritten on every export run; no history. Reads only the columns in `allowlist.READS` (never `in_portfolio`)."""

from __future__ import annotations

import json
from pathlib import Path

from shared import clock, drive
from shared.export import allowlist

LATEST_THESIS = """
SELECT thesis_status FROM card_entries
WHERE stock_id = ? AND thesis_status IS NOT NULL
ORDER BY date DESC, id DESC LIMIT 1
"""


def folder() -> Path:
    return drive.export_dir().parent / "cards"


def path() -> Path:
    return folder() / "latest.json"


def build(conn) -> dict:
    cards = []
    for sid, ticker, company, exchange, sector, status, grade, lynch, last in conn.execute(
            "SELECT id, ticker, company, exchange, sector, status, grade, lynch_type, last_entry FROM stocks ORDER BY ticker, id"):
        thesis = conn.execute(LATEST_THESIS, (sid,)).fetchone()
        cards.append({"ticker": ticker, "company": company, "exchange": exchange, "sector": sector, "status": status,
                      "grade": grade, "lynch_type": lynch, "thesis_status": thesis[0] if thesis else None, "last_entry": last})
    doc = {"schema": 1, "sample": False, "generated_at": clock.utc_iso(), "cards": cards}
    allowlist.check_cards(doc)
    return doc


def read() -> dict | None:
    p = path()
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def write(doc: dict) -> bool:
    """False (nothing written) when the cards are the same as the file's, so `generated_at` alone never makes a new commit."""
    from shared.export.write import _put

    allowlist.check_cards(doc)
    old = read()
    if old is not None and old.get("cards") == doc["cards"]:
        return False
    _put(path(), doc)
    return True


def export(conn) -> bool:
    return write(build(conn))
