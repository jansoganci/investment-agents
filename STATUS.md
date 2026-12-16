# 2026-12-16 | Company comparison

**Stage** — Choosing metrics in [Decision Desk](https://github.com/jansoganci/decision-desk/blob/main/DECISIONS.md). Revenue, gross profit and EPS growth are selected. Propose a metric only if it helps an investment decision and can use existing data or free sources such as SEC or FRED. Backend work has not started.

**Next question** — Should we include free cash flow growth per share? Clarify that the current free_cash measure deducts stock compensation. Discuss one metric at a time.

**Implementation note** — `agents/analysis/measures.py` computes `revenue_growth_3y` using elapsed years and can fall back to shorter history. Check actual dates before labelling a period. Compare computed fields with `shared/export/` and the consumer before planning changes.

**Separate verification** — [#38](https://github.com/jansoganci/investment-agents/pull/38) and [#39](https://github.com/jansoganci/investment-agents/pull/39) merged. The Air version, scale scan, MCD rerun, annual evidence, refreshed publication and Telegram output still need independent confirmation. Do not infer a live run from a merge.
