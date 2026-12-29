# AGENTS.md — investment-agents

A personal investment-advisor system: 4 agents read, research, analyze, and suggest.
The user always makes the decision and places the trades.

## Where to look

- Current work: [STATUS.md](STATUS.md) · scope: [PRODUCT.md](PRODUCT.md) · approved decisions: [DECISIONS.md](DECISIONS.md)
- Names of fields, tables, grades and folders: `docs/GLOSSARY.md`
- Rules and design: `docs/YOL_HARITASI_v2.md`. Read only the section that matches the task.
- For the profile, goal math, backtest results, old-system lessons, or a card / score / technical rule, also read `docs/BAGLAM.md`.
- Old session log (before 2026-12-19): `docs/archive/STATUS_HISTORY.md`. Look there only when you need history.
- At the start of a session, give the user a short Turkish recap: what is done and the next question. If something is missing, ask one clear question instead of making the user explain again.

## Principles

- Agents only suggest. A broker or bank password never enters the system.
- A green list is not a buy signal. Every score has a `reason` sentence next to it.
- `card.md` is append-only: old dated entries stay. The one exception is the header (`status`, `in_portfolio`, `lynch_type`, `grade`, `last_entry`, `sector`). Only code updates it, and each change is also appended as a dated note.
- Agents do not know each other. They communicate only through files and SQLite.
- Code used by more than one agent goes under `shared/`. The code does not know Hermes, and each agent also runs by hand: `python -m agents.<agent>`.
- New code goes under `agents/` and `shared/`. `ajanlar/` is an archive: do not move or rename it unless that is the task.
- The one exception: the Cloudflare Worker of the Daily Radar lives in `cloud/radar-ingest/` (`DECISIONS.md`, 2026-12-27).

## How to work

- Talk to the user in Turkish, plain, so a beginner can follow. Documents, field names and code use the English names from the glossary.
- Before any code change (code, tests, `settings.yaml`, rule cards, prompts), explain in plain words what changes and for which stocks, and wait for the user's "yes". On 2026-11-01 a synonym fix was merged without asking, and that is why. Recording a decision the user already made does not need approval.
- Start a new feature only when the user says so. Build and try one piece at a time, and keep half-built work out of the system running on the Air.
- Do only what was asked and keep the scope narrow. If unsure, ask. If there is a choice, give a recommendation and leave the decision to the user. Prefer the simpler option.
- Git: the production folder stays on `main`. Development happens in a separate worktree and branch. Work on the Air only with explicit permission. When the tests pass, open a pull request. Merge only after the user approves. After the merge, follow the test rules below and remove the branch and worktree. Hermes updates production. If `gh` is not installed, open the pull request on GitHub or give the pull request link. A phase counts as done after its own audit session.
- When progress changes, update STATUS.md in the same batch and keep it short. Separate proposed, merged, tested and live, and link evidence. Record approved decisions in DECISIONS.md with date, reason and scope, and mark superseded ones. Change PRODUCT.md only when scope changes. Never copy private data, raw reports or secrets into these files.

## Environment

- Development is on the main Mac. The system runs on the backup MacBook Air (Hermes). GitHub is the bridge. Code is not written on the Air unless the user explicitly allows that piece of work.
- SQLite lives on the Air's disk (`~/investment-agents-data/`), never in the Drive folder, because sync can corrupt it. A nightly backup is copied to Drive. The Mac has its own development database, and the two never mix.
- The production folder `~/Downloads/investment-agents` stays on `main`. Development uses a separate worktree and branch. Tests and trials use throwaway data, never the production database.
- On Telegram the user's only counterpart is Hermes. It runs only the defined command list and does not change code or rules.
- Secrets live in `.env` and are never committed. Do not read, copy, print or rename any `.env` file; if one is needed, stop and ask.
- Model and budget settings live only in `settings.yaml`. The AI budget is at most 25–30 $ per month.
- Tests: `uv run pytest -q -n auto` runs all of them in parallel; `uv run pytest -q tests/<folder>` runs one part (environment managed with `uv`).

## When to run which tests

1. While writing code: only the tests of the parts you touch.
2. Before opening a pull request: all tests, once. The same code is not tested twice.
3. Only documents changed: no tests.
4. After a merge: all tests again only if `main` had changed in the meantime.

These are software tests: does the code work? Two other checks are never part of them, and passing tests say nothing about either:

- **AI quality** (did the model understand the post?): measured against labels, in its own run, only with the user's approval, because it calls a paid model.
- **Production checks** (is the live system healthy?): on the Air, read-only, reported apart.

## Old project

`../investment-intelligence` (git tag `v1-arsiv`) is only a source library. Do not add it to the workspace or apply its rules. If a file is needed, read it by its full path, copy only the piece that is needed, and add a line to `docs/TASINANLAR.md`.
