# Status

Last update: 2026-12-19. Status words: proposed, merged, tested, live. A merge is not a live run; confirm the Air separately.

## Active work

Yahoo data quality, phase 2.1: four fixes in progress. They block the price-history repair.

## Next steps, in order

1. Finish the four Yahoo phase 2.1 fixes. (in progress)
2. Update the Air and upgrade the database to schema 18 (backup first).
3. Repair TRY=X, GC=F and SPY price history: review the dry-run corrections, then accept with `python -m shared.prices.corrections --symbol X --accept`.
4. Reanalyse affected companies so the cards use the current financial analysis.
5. Export schema 6 and publish to Decision Desk.
6. Acceptance test on the live site, on mobile and on Telegram.

## State of recent work

| Item | State | Evidence |
|---|---|---|
| Yahoo phase 2 (valuation, `prices_effective`, schema 6 export) | merged in both repos; not on the Air | owner report 2026-12-19 |
| Telegram eight-indicator replies and Buffett questions | merged | [#61](https://github.com/jansoganci/investment-agents/pull/61) |
| Finance leases in total debt, RIVN tenfold debt warning | merged | [#62](https://github.com/jansoganci/investment-agents/pull/62) |
| MU shown as two companies in Decision Desk | merged, fixed | [decision-desk #80](https://github.com/jansoganci/decision-desk/pull/80) |
| NVO ADR ratio (1) | confirmed from the SEC filing | owner report 2026-12-19 |
| Production on the Air, live site acceptance | not independently verified | |

## Known facts

- The Air audit has started. The owner is using the app actively as part of testing.
- The KPI set is still open: the eight-indicator reply and the 23-indicator comparison are not settled yet. The owner will return to it.

- Published export is schema 5 with 81 cards. 20 companies have a fundamental analysis. Only MU has the 23-indicator comparison series.
- Not yet verified on the Air: running revision, stored event dates against saved inputs, the GE replay, the scale scan, the production MCD rerun, refreshed publication and Telegram output.

## Repeat

With a trusted sibling Decision Desk checkout and Node 22+, run `DECISION_DESK_DIR=../decision-desk uv run pytest -q tests/analysis/test_comparison.py tests/export/test_comparison_bridge.py`. Without that variable only the Python side is tested.

Decisions: [DECISIONS.md](DECISIONS.md) · Decision Desk: [its STATUS.md](https://github.com/jansoganci/decision-desk/blob/main/STATUS.md) · Older entries: `docs/archive/STATUS_HISTORY.md`
