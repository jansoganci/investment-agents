# EXPORT_PLAN — weekly export of Counter results for Decision Desk

Status: **built (leg 2, owner's "uygula" of 2026-12-05)** on `claude/project-thread-4dso9l`, PR #15; not merged, not on the Air.
Written 2026-12-05 from `main` at `a80a587`. The Decision Desk side is decision-desk PR #38 (`ANALIZ_PLANI.md`,
section "Sözleşme"); both plans use the contract in section 4.

Goal: a read-only section "Yatırım Analizi" in Decision Desk shows the Counter's weekly candidate list, its history and an
all-time summary per name. Investment Agents only writes JSON files; it never reads anything back from Decision Desk.

## 0. Owner decisions (2026-12-05)

1. Weekly value = the Counter run inside the successful `sunday` run's `[started_at, ended_at]`; else the last successful Counter
   run of the ISO week. `window_from` / `window_to` stay in the file.
2. A week belongs to the month, quarter and ISO year of its Thursday.
3. Files go to `DRIVE_DIR/Export/` (the dev Mac points `DRIVE_DIR` at `Investing-dev`). `points` is not exported.
4. Export runs once on Sunday at **12:00 Turkey time** (after the Sunday chain) and again on Monday at 00:05 with `final: true`.
   Backfilled files carry `backfilled: true`.
5. Month / quarter / year and all-time figures are computed in the browser from the weekly files; no extra files.
6. No Cloudflare writes for now (no Worker, no R2, no upload). The data stays in Drive.
7. Phase 1 = weekly candidate list + history + all-time per name. Phase 2 (later) = cards + `missing_data` view. Both read-only.
8. The source of truth is SQLite on the Air; the export only reads it.
9. `sources` is derived from the settings. Backfill takes `grade` from `card_entries`.

## 1. Backend

### 1.1 Files

**Add**

| Path | Job |
|---|---|
| `shared/export/__init__.py` | module note |
| `shared/export/__main__.py` | command line (1.2) |
| `shared/export/weeks.py` | `iso_week(local_date) -> "2026-W49"`, `week_bounds(week)` (Monday 00:00 – Sunday 23:59:59 Turkey time, as UTC), `previous_week(now)`, `thursday(week)` (tests only) |
| `shared/export/select.py` | `pick_run(conn, week) -> Pick`: the week's Counter run and its state `ok` / `empty` / `no_run` (1.4) |
| `shared/export/rows.py` | `rows(conn, pick, backfill=False) -> list[dict]`: a `counts` row → a contract row, adding `ticker`, `exchange`, `grade`, `status` |
| `shared/export/allowlist.py` | `TOP_FIELDS`, `ROW_FIELDS`, `check(doc)`: an unknown field or value stops the write |
| `shared/export/write.py` | `write_week(doc)`, `write_index()`, `write_latest()`: temp file then `os.replace`; never overwrites a `final: true` file |
| `tests/export/` | section 5 |

**Change**

| Path | Change |
|---|---|
| `shared/drive/__init__.py` | `export_dir() -> root() / "Export" / "candidates"`; `"Export"` in `FOLDERS`; one line in the tree comment |
| `docs/SCHEDULE.md` | jobs 8 and 9 (1.3) |
| `docs/GLOSSARY.md` | new names: `export`, `weekly file`, `final`, `backfilled`, `no_run`, `empty` |
| `AGENTS.md` | project map line for `shared/export/`; **Current status** |

**Remove:** nothing.
**Not touched:** `agents/counter/`, `shared/sunday.py`, `shared/db/` (schema), `settings.yaml`.

### 1.2 Command line

```text
uv run python -m shared.export --sunday         Sunday job: if this week's chain finished ok, write the week with final:false
uv run python -m shared.export --final          Monday job: write the ISO week that just ended with final:true (fallback rule if no chain)
uv run python -m shared.export --week 2026-W49  by hand, one week (not if already final); --dry prints instead of writing
uv run python -m shared.export --backfill       past weeks once (backfilled:true, final:true); never touches an existing file; --dry
```

- After every weekly write, `index.json` and `latest.json` are rebuilt from the files in the folder.
- Prints **nothing** when all is well (no Telegram message, like `backup`); prints only an error. `--dry` and `--backfill` print
  a short summary.
- `--sunday` with nothing to do (chain not finished, chain failed, file already written from this run) exits silently.

### 1.3 Hermes jobs (Turkey time)

| # | Job | When | Command |
|---|---|---|---|
| 8 | Export (Sunday) | Sunday 12:00 (`0 12 * * 0`) | `python -m shared.export --sunday` |
| 9 | Export (final) | Monday 00:05 (`5 0 * * 1`) | `python -m shared.export --final` |

The `sunday` row turns `ok` only after the chain returns (`runlog.job_main`), so the export cannot be called from inside the chain;
a separate job keeps the chain unchanged. The chain usually takes 30–60 minutes from 09:00. If it is still running or failed at
12:00, the Sunday file is skipped and the Monday job writes the week (risk 7).

### 1.4 Picking the week's run (`select.pick_run`)

1. Week bounds by Turkey date (Monday 00:00 – Sunday 23:59:59), converted to UTC.
2. Latest `runs` row with `job = 'sunday' AND status = 'ok'` started in the week → the `job = 'counter' AND status = 'ok'` row
   that started inside its `[started_at, ended_at]`.
3. Otherwise (no chain, chain failed, or its Counter step failed): the week's last `job = 'counter' AND status = 'ok'` row.
4. None: `status = "no_run"`, `rows = []`, `run_at`, `window_from`, `window_to` = `null`.
5. The run's `counts` rows = rows whose `run_at` lies in that Counter run's `[started_at, ended_at]` (the Counter takes `run_at`
   after its `runs` row opens). No rows → `status = "empty"` (it ran and found nothing: every name 0 that week), `rows = []`,
   `run_at` = the Counter's `runs.started_at`.
6. `window_to = run_at`, `window_from = run_at − counter.window_days` (today's setting; risk 4).
7. A Counter run by hand also writes `job = 'counter'`; rule 2 separates the chain's run by its time range.

### 1.5 Errors and the `runs` row

- Every call goes through `runlog.job_main("export", …)`: one `runs` row (`running` → `ok` / `error`). **This is the export's only
  write to the database.** Data is read through `db.connect_readonly()`; no data table is written.
- The `/status` warning for a job `running` over an hour covers it.
- Errors: no database / locked (waits 5 s, then error) · `DRIVE_DIR` missing or not writable · allowlist check failed · overwrite of
  a `final: true` file (silent skip for `--sunday` / `--final`; a clear message for `--week`).
- Write order: weekly file → `index.json` → `latest.json`. If cut in the middle, the next run rebuilds `index` and `latest`.

## 2. Database

**Schema change: none.** No upgrade step; `shared.db upgrade` is not needed.

**Read (complete list):**

| Table | Columns | Why |
|---|---|---|
| `runs` | `job`, `started_at`, `ended_at`, `status` | pick the week's run |
| `counts` | `run_at`, `kind`, `key`, `label`, `posts_7d`, `rank`, `has_card` | the rows |
| `stocks` | `id`, `ticker`, `grade`, `status` | `grade` / `status` of stocks with a card |
| `tags` | `maps_to`, `exchange`, `status` | `exchange` (confirmed tags only, most frequent value) |
| `card_entries` | `stock_id`, `date`, `grade` | `--backfill` only: the grade at the week's end |

**Never read:** `holdings`, `other_assets`, `snapshots`, `valuations`, `signals`, `scores`, `settings`, `command_log`, `ai_calls`,
`audits`, `missing_data` (until phase 2), `financials`, `prices`, `bulletins`, `articles`, `readings`, `news_events`,
`alerts_sent`; nor `stocks.in_portfolio`, `counts.points`, `counts.posts_30d`. Locked by a test (section 5).

**Matching `stocks`:** `counts.key` is the ticker; `stocks.ticker` is not unique. Take the row that is not `archived`; if more than
one is left, `grade` / `status` are `null`.

**Backfill (`--backfill`):**
- Every ISO week from the week of the first successful Counter run to the last finished week; weeks with no run get a `no_run` file.
- Every file `backfilled: true`, `final: true`; an existing file is never touched.
- `grade`: the last `card_entries` row with a grade on or before the week's Sunday. `status`: `null` (no history is kept).
  `has_card` and `rank` come from that week's `counts` row (already that day's value).
- `exchange`: today's `tags` (tags keep no history; small risk).

## 3. Drive layout

```text
Investing/                     (dev Mac: Investing-dev; only DRIVE_DIR differs)
└── Export/
    └── candidates/            Decision Desk's base path
        ├── index.json
        ├── latest.json
        ├── 2026-W41.json
        └── 2026-W49.json
```

JSON only, never SQLite. Same layout as Decision Desk's sample (`site/ornek/yatirim/`).

## 4. Contract (identical in decision-desk PR #38)

### 4.1 Weekly file `candidates/YYYY-Www.json`

Top-level fields in this order:

```json
{
  "schema": 1,
  "sample": false,
  "week": "2026-W49",
  "status": "ok",
  "final": false,
  "backfilled": false,
  "run_at": "2026-12-06T06:02:11Z",
  "window_from": "2026-11-29T06:02:11Z",
  "window_to": "2026-12-06T06:02:11Z",
  "generated_at": "2026-12-06T09:00:03Z",
  "sources": ["emtia"],
  "rows": [
    {"kind": "stock", "key": "FCX", "ticker": "FCX", "exchange": "NYSE", "label": "Freeport-McMoRan Inc.",
     "posts_7d": 7, "rank": 1, "has_card": false, "grade": null, "status": null, "source": "emtia"}
  ]
}
```

| Field | Source | Null? |
|---|---|---|
| `schema` | constant `1`; the reader refuses any other value | no |
| `sample` | constant `false` (Decision Desk samples carry `true`) | no |
| `week` | ISO week by Turkey date | no |
| `status` | `ok` / `empty` / `no_run` (1.4) | no |
| `final` | `--sunday` → `false`; `--final`, `--backfill` → `true` | no |
| `backfilled` | `true` only from `--backfill` | no |
| `run_at` | `counts.run_at` (`empty`: the Counter's `runs.started_at`) | `null` for `no_run` |
| `window_from` / `window_to` | 1.4 item 6 | `null` for `no_run` |
| `generated_at` | time of writing (UTC) | no |
| `sources` | the Eye's sites minus `eye.skip_sites` (today `["emtia"]`) | no |
| `rows[].kind` | `counts.kind` | no |
| `rows[].key` | `counts.key` | no |
| `rows[].ticker` | stock: `key` · non_us: `key` if ticker-shaped (`^[A-Z0-9.\-]{1,12}$`), else `null` · commodity / sector: `null` | yes |
| `rows[].exchange` | `tags.exchange` (`maps_to = key`, confirmed, most frequent) | yes |
| `rows[].label` | `counts.label` | yes |
| `rows[].posts_7d` | `counts.posts_7d` | no |
| `rows[].rank` | `counts.rank` | yes |
| `rows[].has_card` | `counts.has_card` as a boolean | no |
| `rows[].grade` | `stocks.grade` (`solid` / `mid` / `weak` / `unclear`); `null` without a card | yes |
| `rows[].status` | `stocks.status` (`candidate` / `watching` / `archived`); `null` without a card | yes |
| `rows[].source` | `"emtia"` for now (the Counter does not count per site) | no |

- Row order is the `counts` order (kind, then rank, then `posts_7d`).
- `rank` is given within **every** kind (stock, non_us, commodity, sector) among rows without a card; only stock rows with a card
  have `rank: null`.
- `key` is opaque to the reader and stays the same for a name across weeks, with one known exception: a non_us name whose tag later
  gets a ticker (`/tag`) switches `key` from the name to the ticker, so the all-time view shows two rows (not fixed).
- Display (Decision Desk): `grade` / `status` of a row without a card show "kart yok"; other `null`s show "veri yok".

### 4.2 `candidates/index.json`

```json
{"schema": 1, "sample": false, "latest": "2026-W49", "generated_at": "2026-12-06T09:00:03Z",
 "weeks": ["2026-W41", "2026-W42", "2026-W49"]}
```

`weeks` = every ISO week from the first file to `latest`, no gaps (`no_run` weeks have a file). A listed file that cannot be
opened is shown as missing data, not as `no_run`.

### 4.3 `candidates/latest.json`

An exact copy of the newest weekly file (it may be `final: false`; Decision Desk shows "geçici").

### 4.4 Aggregation rules (in the browser; for reference)

Only `posts_7d` is summed, never `posts_30d`. A `no_run` week is left out and shown as missing data; an `empty` week is 0. A week
belongs to the month / quarter / ISO year of its Thursday: `2026-W53` (2026-12-28 … 2027-01-03) → December 2026. Windows slide
with the run time, so sums are approximate (risk 2).

## 5. Tests (`tests/export/`, a fake database, frozen clock)

1. Picking: the Counter inside the chain wins over a later hand run in the same week · chain failed → fallback · no Counter run →
   `no_run` · ran with no rows → `empty`.
2. Weeks: Sunday 23:30 Turkey time stays in its week · Monday 00:30 Turkey time (still Sunday in UTC) is the new week · `2026-W53`
   bounds, its Thursday is in December 2026.
3. Rows: a carded stock has `rank: null` and a grade / status · a card-less one has `null`s · non_us ticker vs plain name · two
   `stocks` rows with one ticker → the one not archived; two active → `null`.
4. Allowlist: `points`, `posts_30d`, `in_portfolio` never appear · an unknown field stops the write · the code never opens
   `holdings`, `snapshots`, `other_assets`, `valuations` (checked with an SQLite authorizer).
5. Writing: a `final: true` file is never overwritten · no half-written file · `index.weeks` has no gaps · `latest` = newest file.
6. `--sunday`: chain still `running` → silent · called twice → the second is silent and the file is unchanged.
7. `--backfill`: grade from `card_entries`, status `null`, `backfilled: true`; existing files untouched.
8. The whole test suite passes.

## 6. Rollout

1. "uygula" → one branch, one PR; code and tests in small slices (fixed rule 5: nothing half-built reaches the Air).
2. Main Mac: `--backfill --dry` on the dev database, then `--backfill` into `Investing-dev/Export/candidates/`; read the files together.
3. Merge into `main` with the owner's approval (AGENTS.md merge rule).
4. Air: `git pull --ff-only` (no database upgrade) → `python -m shared.export --backfill` by hand → the owner reads the files in Drive.
5. Register jobs 8 and 9 with Hermes; update `docs/SCHEDULE.md`.
6. After the first real Sunday and Monday: check `final: false` → `true`, `index.json`, `latest.json`.

## 7. Risks

1. **Drive sync delay:** files reach Drive within minutes. Only the Air writes them, so no conflict is expected.
2. **Sliding window:** consecutive 7-day windows can overlap or leave a gap; month / year sums are approximate. The window dates are
   in every file.
3. **Identity:** the ticker is a label, identity is the CIK (the Exxon CIK question is open). `SAIL` / `SAIL.NS` stay two keys.
4. **Setting change:** if `counter.window_days` changes, past window dates are computed wrongly (no change planned).
5. **Backfill:** no `status`; `exchange` is today's value.
6. **Privacy:** portfolio data leaking; guarded by the allowlist and the authorizer test.
7. **Chain still running or failed at 12:00:** no Sunday file; Monday 00:05 writes the week as `final`. Nothing lost, only later.

## 8. Undo

- Remove Hermes jobs 8 and 9 → the export stops.
- `Investing/Export/` can be deleted; nothing else in the system reads it.
- Code: `git revert -m 1` the merge. No schema change, so no data to undo; `export` rows stay in `runs` (harmless).

## 8a. Ajan cards (`cards/latest.json`, 2026-12-06, my "uygula" for decision-desk `AJAN_PLANI.md`)

- One file, `Investing/Export/cards/latest.json`, overwritten when the cards change (no history; `generated_at` alone never rewrites it).
- Written by `--sunday` and `--final` (always, even in a week with no Counter run) and by hand with `--cards [--dry]`.
- Fields: `schema`, `sample`, `generated_at`, `cards[]` = `ticker`, `company`, `exchange`, `sector`, `status`, `grade`, `lynch_type`,
  `thesis_status` (the card's last entry that has one), `last_entry`. Checked by `allowlist.check_cards`; every stock, all statuses.
- Reads `stocks` (`id`, `ticker`, `company`, `exchange`, `sector`, `status`, `grade`, `lynch_type`, `last_entry`) and `card_entries`
  (`thesis_status`) only; `in_portfolio` and the portfolio tables stay refused by the authorizer.
- `--publish` copies it to decision-desk `veri/analiz/cards/latest.json` (setting `export.publish_cards_path`), in the same commit as the weeks.
- **Extended 2026-12-06 (`docs/EXPORT_CARDS_PLAN.md`):** the card file is also written per ISO week (`cards/YYYY-Www.json`;
  `latest.json` = a copy of the newest), with `week` / `final` / `backfilled` and a `missing` list per card. That plan wins where
  the lines above differ.

## 9. Future ways to connect real data (not chosen)

1. The Air pushes `Export/candidates/` to a private GitHub repo; a Cloudflare Pages build reads it.
2. The Air uploads the files to Cloudflare R2; a Worker serves them read-only.
3. A Worker reads `Export/candidates/` through the Google Drive API (the data stays in Drive).
4. A small read-only server on the Air behind Cloudflare Tunnel with Access.
5. Upload to Cloudflare D1 / KV, if queries are ever needed.

In every option only the export files move; SQLite never leaves the Air.
