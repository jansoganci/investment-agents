# EXPORT_CARDS_PLAN — weekly card files and missing figures for Decision Desk

## Current contract · 2026-12-15

The reader must support both schemas before enabling this writer. New live card files use schema 2.
Schema 1 remains valid for old and backfilled weeks. Neither the weekly counter nor the database changes.
This section supersedes the original schema 1 plan below.

- Each schema 2 card adds `analysis`. It is null by default. Only a matching card with an explicit
  `publish: yes` header and fundamental records is eligible. No export sets this permission.
- `analysis.grade_history` is the complete ordered list of fundamental entries for that stock, each containing
  only `date` and `grade`. The insertion order matches Agent 3. Separate entries on the same day are retained.
  Each file is self-contained. Never concatenate weeks or infer a new analysis from a repeated weekly grade.
- `analysis.price` is either null or the raw close `value` and its trading day `as_of` from the latest matching
  fundamental block. The analysis day, filing date and the date of the Treasury yield are not fallback quote dates.
  Legacy cards without a dated quote keep a null price until a new analysis supplies it.
- The exporter never sends the full Markdown, the portfolio, valuations or sell questions. Disabling publication
  affects future exports only. Existing finalized files and their history are preserved.

## Original plan

Status: **built (leg 2), 2026-12-06** — the owner approved building it right after the plan ("bitince başlat, implement et",
2026-12-06). Stacked on the cards branch (PR #19, on the publish PR #17); merge those first. Written from `main` at `ef5c6ad`.

Decision Desk side: decision-desk `AJAN_GECMIS_PLANI.md` (the "Eksik veri" tab and the single-stock week-by-week view). This plan
extends the card export that decision-desk `AJAN_PLANI.md` (PR #39) defines (`Export/cards/latest.json`); it changes nothing in
`Export/candidates/` (`docs/EXPORT_PLAN.md`) and nothing in the database.

Defaults chosen without asking (one sentence from the owner changes any of them) are marked **Default**.

## 0. Why a change is needed

| Decision Desk needs | In the export today? |
|---|---|
| weeks with no run / unreadable / provisional / backfilled | yes (`candidates/` weekly files) |
| a name's posts and rank week by week | yes (`candidates/` weekly files) |
| a stock's grade, Lynch type, thesis status and status week by week | **no**: `candidates/` carries `grade` / `status` only for carded stocks counted that week; #39's `cards/latest.json` keeps no history |
| the figures agent 3 could not find, per stock | **no**: `missing_data` is not exported (`EXPORT_PLAN.md` section 0 item 7 left it for phase 2) |

## 1. What changes

1. The card file of #39 is also written **per ISO week**: `Export/cards/YYYY-Www.json`, with the same week, `final` and
   `backfilled` rules as `candidates/`. `cards/latest.json` stays, as an exact copy of the newest weekly card file.
2. Top-level fields `week`, `final`, `backfilled` are added.
3. Every card gets `missing`: the open missing-figure questions at the time of writing, or `null` when not known (backfill).

**Default:** no separate `missing/` folder; one file family, one allowlist, one publish path. `schema` stays `1` (the card file has
not been published yet; readers ignore unknown fields).

## 2. Contract: `Export/cards/YYYY-Www.json`

```json
{
  "schema": 1,
  "sample": false,
  "week": "2026-W49",
  "final": false,
  "backfilled": false,
  "generated_at": "2026-12-06T09:05:30Z",
  "cards": [
    {"ticker": "FCX", "company": "Freeport-McMoRan Inc.", "exchange": "NYSE", "sector": "Materials",
     "status": "watching", "grade": "mid", "lynch_type": "cyclical", "thesis_status": "intact", "last_entry": "2026-11-12",
     "missing": [{"figure": "interest", "year": "2025", "since": "2026-11-02"}]}
  ]
}
```

| Field | Source | Null? |
|---|---|---|
| card fields of #39 | `stocks` (`ticker`, `company`, `exchange`, `sector`, `status`, `grade`, `lynch_type`, `last_entry`) + the last `card_entries.thesis_status` | as in #39 |
| `week`, `final`, `backfilled` | same as `candidates/` (`--sunday` → `final: false`; `--final`, `--backfill` → `true`) | no |
| `missing` | list (empty = nothing open) | `null` in backfilled files |
| `missing[].figure` | `missing_data.figure` (one of the 18 codes in `agents/analysis/ask.py`) | no |
| `missing[].year` | `missing_data.year` (`"2025"` or `"TTM 2026-09-30"`) | yes |
| `missing[].since` | `missing_data.created_at`, date part | no |

Which questions are listed (the same rule as the Wednesday message, `shared/open_items.py`, **without** the holdings section):
- open rows only, and not answered by a user figure (`agents.analysis.ask.pending`);
- `archived` stock → `missing: []`;
- `candidate` stock → questions older than 28 days are left out (no figure hunting for candidates the owner does not watch);
- `watching` stock → all.
- `stocks.in_portfolio` is **never read**. A held stock that is still `candidate` therefore loses its old questions here, unlike in
  the Wednesday message; accepted (the export must not reveal holdings).

Order: cards as in #39; `missing` by year, then figure.

## 3. Backfill

`--backfill` writes `cards/YYYY-Www.json` for the same weeks as `candidates/` (from the first successful Counter run to the last
finished week), `backfilled: true`, `final: true`; an existing file is never touched.

- A stock is in a week's file when it has a `card_entries` row dated on or before that week's Sunday.
- `grade`, `lynch_type`, `thesis_status`: the last non-null value of each, on or before that Sunday (each column on its own).
- `last_entry`: the last `card_entries.date` on or before that Sunday.
- `ticker`, `company`, `exchange`, `sector`: today's `stocks` values (no history is kept; same small risk as `candidates/`).
- `status`: `null`. `missing`: `null`.

## 4. Code (leg 2)

| Path | Change |
|---|---|
| `shared/export/cards.py` | (from #39) `cards(conn, week, backfill=False) -> dict`; adds `week` / `final` / `backfilled` and `missing` |
| `shared/export/allowlist.py` | card top fields + `missing` item fields (`figure`, `year`, `since`); `check_cards(doc)`; the read authorizer allows `missing_data` (`id`, `stock_id`, `year`, `figure`, `status`, `created_at`) and `financials` (`stock_id`, `figure`, `period_end`, `source`, `void`) — the columns `ask.pending` needs, nothing else |
| `shared/export/write.py` | `write_cards_week(doc)` + `write_cards_latest()`; temp file then `os.replace`; never overwrites a `final: true` file |
| `shared/export/run.py` | `--sunday`, `--final`, `--week`, `--backfill` write the card file of the same week right after the candidates file |
| `shared/export/publish.py` | already copies `cards/` after #39; the allowlist re-check uses `check_cards` for `cards/*.json` |
| `tests/export/test_cards.py` | section 5 |
| `docs/GLOSSARY.md` | `card file`, `missing` (export field) |
| `AGENTS.md` | **Current status** line |

**Not touched:** `shared/db/` (no schema change, no upgrade), `agents/`, `shared/open_items.py`, `shared/sunday.py`, Hermes jobs
(jobs 8 and 9 already run the export), `settings.yaml`.

**Default:** if #39's IA part is not merged when this is built, this PR is stacked on its branch and says so.

## 5. Tests

1. A weekly card file has `week` / `final` / `backfilled`; `latest.json` = the newest weekly card file.
2. `missing`: an open row is listed · a row answered by a user figure is not · `archived` → `[]` · a candidate question 29 days old
   is not listed, a 27-day one is · a watched stock keeps an old question.
3. `in_portfolio`, `holdings`, `snapshots`, `other_assets`, `valuations` are never read (SQLite authorizer, as in `EXPORT_PLAN.md`).
4. Backfill: grade / type / thesis from `card_entries` on or before the Sunday, each column on its own; a stock with no entry yet is
   absent; `status` and `missing` are `null`; existing files untouched.
5. A `final: true` card file is never overwritten; an unknown field stops the write.
6. The whole suite passes.

## 6. Rollout

1. Merge (owner).
2. Air: `git pull --ff-only` (no database upgrade) → `python -m shared.export --backfill` (writes the missing weekly card files only)
   → `python -m shared.export --publish`.
3. Next Sunday / Monday jobs write both families by themselves.

## 7. Risks

1. **Backfill has no status and no missing list.** Shown as "veri yok" in Decision Desk.
2. **A question's `since` is its first ask,** not the last analysis; a question that closed and reopened keeps a new row (new date).
3. **`missing` mirrors `ask.pending`:** if the Wednesday rule changes, change both (one shared helper in leg 2).
