# Investment Agents

A personal investment-research system. Agents read, research, analyse and monitor companies and suggest. The owner makes every investment decision and places every trade.

## Scope

- Agent 1 (Eye) collects posts and keeps their original text. Radar, a layer without an agent number between Eye and Research,
  makes them findable ([design](docs/RADAR_SEARCH.md), search merged, used by hand). Neither draws a conclusion.
- Agent 5 (Interpretation) answers my questions from the stored news, with sources, and interprets apart: first version [written](docs/INTERPRETATION_AGENT.md), not live. Wider economic work is
  planned, not built. [Notebook](docs/INTERPRETATION_AGENT_NOTES.md).
- Agent 3 computes company measures in `agents/analysis/`. A calculated value does not automatically belong on the website.
- `shared/export/` controls the company data sent to [Decision Desk](https://github.com/jansoganci/decision-desk). Holdings, personal notes and raw source text never go into company exports.
- Decision Desk validates company cards and shows them next to independent institutional research. The website is built there, not here.
- A private Daily Radar feed for Decision Desk (title, link, one-line summary, tags) is in phase P2; nothing is delivered
  yet. Article bodies and portfolio data never leave the database. [Contract](docs/RADAR_CONTRACT.md).
- The production SQLite database on the Air is the source of truth.

## Where things live

- Rules and working agreements: [AGENTS.md](AGENTS.md)
- Roadmap and design: [docs/YOL_HARITASI_v2.md](docs/YOL_HARITASI_v2.md) · export plan: [docs/EXPORT_CARDS_PLAN.md](docs/EXPORT_CARDS_PLAN.md)
- Approved decisions: [DECISIONS.md](DECISIONS.md) · current work: [STATUS.md](STATUS.md)
