# Investment Agents

Research, analyse and monitor companies. The owner makes investment decisions and places trades. The production SQLite database on the Air is the local source of truth.

- Agent 3 computes company measures in `agents/analysis/`. A calculated value does not automatically belong on the website.
- `shared/export/` controls the company data sent to [Decision Desk](https://github.com/jansoganci/decision-desk). Keep holdings, personal notes and raw source text out of company exports.
- Decision Desk validates and presents company cards alongside independent institutional research. The website is built there.

[Roadmap](docs/YOL_HARITASI_v2.md) · [Export plan](docs/EXPORT_CARDS_PLAN.md) · [Decisions](DECISIONS.md) · [Next task](STATUS.md)
