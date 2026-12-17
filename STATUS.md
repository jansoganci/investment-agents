# 2026-12-17 | Company comparison handover

**Resume here** | The [23 indicators in eight categories](https://github.com/jansoganci/decision-desk/blob/main/DECISIONS.md) and the [Decision Desk interface](https://github.com/jansoganci/decision-desk/pull/76) are implemented. The remaining check is a real schema 5 card from the Air through to the website. The Decision Desk main branch at `9455b13` still contains schema 4 with 80 cards, 19 analyses and no `analysis.comparison`. Older cards remain readable. New eligible analyses generate the series. Merging code does not refresh old cards.

## Merged and tested

- [#51](https://github.com/jansoganci/investment-agents/pull/51), [#52](https://github.com/jansoganci/investment-agents/pull/52) and [#53](https://github.com/jansoganci/investment-agents/pull/53) added the comparison calculations, separate fiscal year and trailing rows, restricted export and offline reader test. Keep grading inputs separate from comparison periods.
- [#54](https://github.com/jansoganci/investment-agents/pull/54) and [#55](https://github.com/jansoganci/investment-agents/pull/55) corrected split handling, diluted earnings, rounding, common earnings for P/E and comparison returns. The saved six-company replay verified KO, GE and BA earnings, BA P/E, MCD returns and a synthetic 3-for-2 split. NVDA and MSFT held steady. The replay initially failed on MCD share history and reader field validation.
- [#56](https://github.com/jansoganci/investment-agents/pull/56) passed 402 selected offline tests. Hermes recovered all seven MCD share rows and PEG 1.8846. [Reader #75](https://github.com/jansoganci/decision-desk/pull/75) accepted six saved cards and rejected all eight extra-field cases.
- [#57](https://github.com/jansoganci/investment-agents/pull/57) resolves historical prices, dividends and splits in the exchange time zone on each date. 22 price tests and two share regressions passed. The earlier Air experiment with temporary date conversion restored GE share changes. The merged revision still needs confirmation with the saved Air inputs.

## Next session

1. Check the Air revision and compare stored event dates against saved inputs read-only. An isolated reimport retained both dates for one split. Avoid bulk reimports. No production repair or deployment was confirmed.
2. Replay GE once in isolated directories with the saved inputs on #57 or later. Expected 1/3/5-year share changes are −2.2113%, −4.6924% and −4.3014%, with trailing EPS 8.671974. Keep GE returns blank where consolidated inputs are missing. Retain missing GE trailing adjusted cash flow and NVDA five-year cash flow growth when components are absent.
3. Check an eligible real schema 5 export in the [Decision Desk interface](https://github.com/jansoganci/decision-desk/pull/77) before publishing. Verify period dates, units and missing values. No need to rerun all 80 cards. Keep holdings, private notes and raw inputs out of exports.

**Repeat** | With a trusted sibling Decision Desk checkout and Node 22+, run `DECISION_DESK_DIR=../decision-desk uv run pytest -q tests/analysis/test_comparison.py tests/export/test_comparison_bridge.py`. The bridge uses temporary data and Drive directories. Without that variable it tests the Python side only.

[Calculation decisions](DECISIONS.md) · [Decision Desk handover](https://github.com/jansoganci/decision-desk/blob/main/STATUS.md)

**Separate verification** | [#38](https://github.com/jansoganci/investment-agents/pull/38) and [#39](https://github.com/jansoganci/investment-agents/pull/39) merged. The Air version, scale scan, production MCD rerun, annual evidence, refreshed publication and Telegram output still need independent confirmation. Do not infer a live run from a merge.
