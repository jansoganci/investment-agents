# 2026-12-16 | Company comparison

**Stage** — Choosing metrics in [Decision Desk](https://github.com/jansoganci/decision-desk/blob/main/DECISIONS.md). No new computation, export or scoring change approved in this round.

**Next question** — Revenue growth over 3 years only, 1/3/5 or 1/3/5/10? The middle option is a proposal. Discuss one metric at a time.

**Implementation note** — `agents/analysis/measures.py` computes `revenue_growth_3y` using elapsed years and can fall back to shorter history. Check actual dates before labelling a period. Compare computed fields with `shared/export/` and the consumer before planning changes.

**Separate verification** — [#38](https://github.com/jansoganci/investment-agents/pull/38) and [#39](https://github.com/jansoganci/investment-agents/pull/39) merged. The Air version, scale scan, MCD rerun, annual evidence, refreshed publication and Telegram output still need independent confirmation. Do not infer a live run from a merge.
