# Status

Last update: 2026-12-19. Status words: proposed, merged, tested, live. A merge is not a live run; confirm the Air separately.

## Active work

Local SEC/Yahoo source archive: implemented and tested in an isolated review branch, `feat/source-data-archive-4294413d`; not merged or deployed. Schema 19 is additive. No production migration or live analysis was run. Scope, offline replay evidence and owner-only deployment/rollback steps: [SOURCE_ARCHIVE.md](docs/SOURCE_ARCHIVE.md).

Verification (follow-up): 102 targeted tests pass, including 39 local backup/restore cases and four network-free HTTP cases. The broader guarded suite reports 1363 passed, 8 deselected; it omits the 13-test HTTP module, whose four network-free cases are included in the targeted result. The remaining 17 network/localhost cases are blocked, **not passing**. No Docker/Podman executable or existing CI workflow was available; no service, CI workflow or permission relaxation was added. Independent pre-commit review passed with no security or logic blockers. Full-suite acceptance remains partial; production acceptance is not performed. Direct SEC timeout/gzip error-event coverage and replay with user financial overrides remain documented limits.

The follow-up keeps the nightly DB-to-existing-Drive backup unchanged. A manual offline-local matched DB/object bundle now supports verified restore into a new local directory, without uploads or automatic retention. Fetch and inspection no longer create use links; actual calculation, quote cross-check and AI-input boundaries link consumed records explicitly. No schema/formula/prompt/export change.

Production acceptance of the Yahoo data-quality work on the Air. Yahoo phase 2 and phase 2.1 are both merged to `main` and not deployed.

## Next steps, in order

1. Update the Air and upgrade the database to schema 18 (backup first).
2. Repair TRY=X, GC=F and SPY price history: review the dry-run corrections, then accept with `python -m shared.prices.corrections --symbol X --accept`. The command's `--dry` is read-only and refuses an old database.
3. Reanalyse affected companies so the cards use the current financial analysis.
4. Export schema 6 and publish to Decision Desk.
5. Acceptance test on the live site, on mobile and on Telegram.

## State of recent work

| Auditor scope rule and FCF period in Telegram | merged; not deployed | branch `claude/auditor-scope-fcf-period`; `tests/test_auditor.py`, `tests/analysis/test_kpi_messages.py`; 1286 tests pass |

The figure and reading rule cards now tell the auditor to match scope (consolidated or segment), period and unit; evidence of another scope gives `not_found`, a same-scope contradiction still fails. Telegram `card` and `analyze` show the FCF yield with its period from `fcf_window` (TTM or fiscal year). Formulas and export schema unchanged.


| Item | State | Evidence |
|---|---|---|
| Yahoo phase 2 (valuation, `prices_effective`, schema 6 export) | merged in both repos; not on the Air | owner report 2026-12-19 |
| Yahoo phase 2.1 (correction command, share-count date, split guard, unknown currency) | merged; not deployed | branch `claude/yahoo-final-fixes`; `tests/test_yahoo_final_fixes.py` (24); Phase 2.1 report in the audit folder |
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
