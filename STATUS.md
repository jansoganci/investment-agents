# 2026-12-16 | Company comparison

**Stage** | [All eight categories selected](https://github.com/jansoganci/decision-desk/blob/main/DECISIONS.md). Backend and UI changes have not started.

**Next step** | Map each approved field and period from calculation to export and Decision Desk consumption. Identify gaps and tests before implementation. Reuse existing sources and avoid new AI calls.

**Valuation** | Reuse dated pe, peg, fcf_yield_latest and fcf_yield without changing formulas. The average uses available adjusted cash flows from the last three periods (minimum two) and the same market value as the latest yield.

**Competitive advantage** | Show the existing moat kind, evidence status and date from the same assessment. No new AI call or score.

**Capital allocation** | No new qualitative AI assessment. Keep development and testing costs low. Existing dividend coverage across years is distinct from each period’s payout ratio. Verify zero dividends separately from missing data.

**Capital efficiency** | Display both returns by fiscal year and TTM. Existing summary measures do not provide the full series. Keep scoring separate.

**Financial strength** | Check current asset coverage for the current ratio. The existing interest cover skips net cash companies. Verify period coverage and display logic separately from scoring.

**Cash flow** — The three-year conversion ratio requires three complete fiscal years and a separate TTM ratio. The existing cash_conversion can use two observations. Check period coverage before reuse.

**Implementation note** — `agents/analysis/measures.py` computes `revenue_growth_3y` using elapsed years and can fall back to shorter history. Check actual dates before labelling a period. Compare computed fields with `shared/export/` and the consumer before planning changes.

**Separate verification** — [#38](https://github.com/jansoganci/investment-agents/pull/38) and [#39](https://github.com/jansoganci/investment-agents/pull/39) merged. The Air version, scale scan, MCD rerun, annual evidence, refreshed publication and Telegram output still need independent confirmation. Do not infer a live run from a merge.
