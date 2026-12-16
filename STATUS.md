# 2026-12-16 | Company comparison

**Stage** | [All eight categories selected](https://github.com/jansoganci/decision-desk/blob/main/DECISIONS.md). [Calculator #51](https://github.com/jansoganci/investment-agents/pull/51) and [reader #73](https://github.com/jansoganci/decision-desk/pull/73) merged. Schema 5 adds analysis.comparison to the company export. Existing entries are unchanged. Only new in-scope analyses generate the series.

**Offline verification** | [Producer #52](https://github.com/jansoganci/investment-agents/pull/52) merged. Six fixtures passed the restricted export and Decision Desk reader. KO retains FY2025 and the 2026-04-03 TTM as separate rows. No production deployment or bulk refresh. New analyses on an updated Air will populate the series. Older cards stay readable.

**Repeat** | With a trusted sibling Decision Desk checkout and Node 22+, run `DECISION_DESK_DIR=../decision-desk uv run pytest -q tests/analysis/test_comparison.py tests/export/test_comparison_bridge.py`. The bridge uses temporary data and Drive directories. Without that variable it tests the Python side only.

**Next step** | Use the comparison series for UI design. Verify a newly generated company card on the Air separately before assuming live coverage. No changes to scoring, valuations or scheduled jobs.

**Valuation** | Reuse dated pe, peg, fcf_yield_latest and fcf_yield without changing formulas. The average uses available adjusted cash flows from the last three periods (minimum two) and the same market value as the latest yield.

**Competitive advantage** | Show the existing moat kind, evidence status and date from the same assessment. No new AI call or score.

**Capital allocation** | No new qualitative AI assessment. Keep development and testing costs low. Existing dividend coverage across years is distinct from each period’s payout ratio. Verify zero dividends separately from missing data.

**Capital efficiency** | Display both returns by fiscal year and TTM. Existing summary measures do not provide the full series. Keep scoring separate.

**Financial strength** | Check current asset coverage for the current ratio. The existing interest cover skips net cash companies. Verify period coverage and display logic separately from scoring.

**Cash flow** — The three-year conversion ratio requires three complete fiscal years and a separate TTM ratio. The existing cash_conversion can use two observations. Check period coverage before reuse.

**Implementation note** — `agents/analysis/measures.py` computes `revenue_growth_3y` using elapsed years and can fall back to shorter history. Check actual dates before labelling a period. Compare computed fields with `shared/export/` and the consumer before planning changes.

**Separate verification** — [#38](https://github.com/jansoganci/investment-agents/pull/38) and [#39](https://github.com/jansoganci/investment-agents/pull/39) merged. The Air version, scale scan, MCD rerun, annual evidence, refreshed publication and Telegram output still need independent confirmation. Do not infer a live run from a merge.
