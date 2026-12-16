"""SEC fixtures → isolated ledger + card → restricted export → optional real Decision Desk reader.

Set DECISION_DESK_DIR to a trusted checkout of decision-desk to exercise its Node reader.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import subprocess

import pytest

from agents.analysis import run as analyst
from shared import drive
from shared.export import cards, run
from tests.fixtures.loader import FixtureSources


def test_company_periods_round_trip(db, env):
    source = FixtureSources()
    for symbol in ("KO", "NVDA", "NVO", "PLTR", "RIVN", "JPM"):
        analyst.analyze(db, symbol, source, today="2026-12-16", use_ai=False)
    rows = db.execute(
        "SELECT period_type, period_end FROM financials JOIN stocks ON stocks.id=stock_id "
        "WHERE ticker='KO' AND figure='revenue'").fetchall()
    assert ("annual", "2025-12-31") in rows and ("ttm", "2026-04-03") in rows
    assert len(rows) == len(set(rows))
    assert db.execute("SELECT count(*) FROM ai_calls").fetchone()[0] == 0
    assert drive.find_card("KO").is_relative_to(env["drive"])

    conn = run.connect()
    try:
        doc = cards.build(conn, "2026-W51", False, now=datetime(2026, 12, 16, tzinfo=timezone.utc))
    finally:
        conn.close()
    assert doc["schema"] == 5
    assert cards.write(doc)
    assert not cards.write(doc)
    loaded = json.loads(cards.path().read_text())
    assert loaded == doc
    series = {c["ticker"]: c["analysis"]["comparison"] for c in loaded["cards"]}
    assert series["JPM"] is None
    assert series["NVO"]["ttm"] is None
    assert series["NVO"]["conversion_ttm"] is None
    assert series["RIVN"]["growth"][-1]["eps"] is None
    assert series["KO"]["ttm"]["end"] == "2026-04-03"
    assert series["NVDA"]["annual"][-1]["end"] == "2026-01-25"
    nvda = series["NVDA"]["growth"][0]
    assert nvda["shares"] == pytest.approx(24397.5 / 24655 - 1)
    assert nvda["fcf_per_share"] == pytest.approx((119765 / 24397.5) / (66351 / 24655) - 1)
    assert nvda["eps"] == pytest.approx((192880 / 24397.5) / (86597 / 24655) - 1)
    assert series["PLTR"]["annual"][-1]["end"] == "2025-12-31"
    assert [r["end"] for r in series["KO"]["annual"]] == [f"{y}-12-31" for y in range(2021, 2026)]
    if root := os.environ.get("DECISION_DESK_DIR"):
        reader = Path(root).resolve() / "site/agents/temel.js"
        subprocess.run(["node", "--input-type=module", "-e", """
            import {pathToFileURL} from 'node:url';
            import {readFileSync} from 'node:fs';
            import assert from 'node:assert/strict';
            const {kartDosyasi} = await import(pathToFileURL(process.argv[1]));
            const doc = JSON.parse(readFileSync(process.argv[2], 'utf8'));
            assert.ok(kartDosyasi(doc));
            doc.cards.find(c => c.ticker === 'KO').analysis.comparison.annual[0].note = 'private';
            assert.equal(kartDosyasi(doc), false);
        """, str(reader), str(cards.path())], check=True)
