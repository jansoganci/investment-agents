# Radar enrichment export — `radar.v2`

What the AI enrichment found, projected into the cloud copy for the frontend. News itself stays `radar.v1`
([RADAR_CONTRACT.md](RADAR_CONTRACT.md), [RADAR_SYNC.md](RADAR_SYNC.md)); `radar.v2` only adds beside it.

**State: built and tested locally. Not wired in, not deployed, no cloud operation made.** The tables, routes and local ledger
below exist only as files until the [integration steps](#integration) are done.

Sections: [Rules for the frontend](#rules-for-the-frontend) · [Tables](#tables) · [Records](#records) ·
[Queries](#queries) · [Synchronization](#synchronization) · [Cost](#cost) · [Limitations](#limitations) ·
[Integration](#integration)

## Rules for the frontend

1. **Never add columns together.** A signal sits in exactly one `family`. A commodity has no single "direction".
2. **Facts and non-facts stay apart.** `counted = 1` only for the five families of facts.
3. **No record is not "neutral".** An article without an `analyses` row has not been analysed.
4. **`stale = 1`** means: what is shown comes from an older version of the article or of the prompt.
5. **Join on the article id:** `analyses.article_id` = `event_articles.article_id` = `items.id`. Always `LEFT JOIN` from
   `items`; a `radar.v2` id may be ahead of or behind `items` for one sync.
6. **Filter by the window** (`day >= enrich_syncs.window_from`). After a busy day, expired rows can wait for the next sync.
7. **Show how fresh it is** from the newest completed `enrich_syncs` row: `completed_at` and `health`.
8. There is **no text** of a post: no quotation, summary, title or body. Titles and links come from `items`.

| `family` | Means | Counted |
|---|---|---|
| `observed` | a price that was seen to move | yes |
| `supply_pressure` | what a supply driver does to the price | yes |
| `demand_pressure` | what a demand driver does to the price | yes |
| `inventory_pressure` | what a stock change does to the price | yes |
| `reported` | another reported figure (volume, revenue, a company's selling price …) | yes |
| `forecast` | somebody expects it | no |
| `hypothesis` | the rules infer it for a group (`group:producers:copper`) | no |
| `unconfirmed` | planned, alleged, capacity talk or not confirmed | no |

`direction`: `positive`, `negative`, `neutral`, `mixed`, `unknown`. `mixed` and `unknown` are answers; show them as such.
`confidence`: `low`, `medium`, `high`, as the impact rules give it. There is no score and no percentage.

## Tables

D1, `cloud/radar-ingest/src/enrichment/migrations/0002_enrichment.sql` (proposed).

| Table | One row per | Key | Read it for |
|---|---|---|---|
| `events` | unique development | `id`; index `(day, id)` | the event list; `body` is the event record |
| `event_articles` | article in an event | `(article_id, event_id)`; index `event_id` | article → events |
| `event_entities` | entity of an event | `(type, key, day, event_id)` | entity → events, newest first |
| `signals` | signal of any record | `(entity, family, day, owner_id, n)`; index `owner_id` | the board per entity |
| `analyses` | article that was taken up | `article_id` | status, freshness, what belongs to no event; `body` |
| `enrich_syncs` | sync | `sync_id` | how complete and how fresh the copy is |
| `enrich_batches` | batch | `(sync_id, batch_id)` | internal |

`signals.owner_id` is an event id (`ev_…`) or an article id (64 hex). `meta` gets `enrich_schema_version`, `enrich_epoch`,
`enrich_watermark`, `enrich_paused`.

## Records

A complete synthetic example, built by the real projection:
[consumer_example.json](../tests/radar/export_v2/fixtures/consumer_example.json) (`batches[].events`, `batches[].analyses`,
`commit`). It shows seven of the eight families (all but `demand_pressure`) and a flagged claim.
Rewrite it with `uv run python -m tests.radar.export_v2.example`.

The shape is closed: exactly these fields, in this order. Validators: `shared/radar/export_v2/contract.py` and
`cloud/radar-ingest/src/enrichment/contract.js`; shared cases in `tests/radar/export_v2/fixtures/contract_cases.json`.

**Event** (`events.body`)

| Field | Content |
|---|---|
| `id` | `ev_` + 20 hex |
| `day`, `first_day` | newest and oldest article day in it |
| `first_article_id` | the article that opened it; `null` once that one left the window |
| `confidence` | the strongest of its counted signals (of all signals when none is counted) |
| `uncertainty` | `articles`, `sources` (of the whole event); `counted_signals`, `uncounted_signals`, `flagged_claims` (of what is listed); `truncated` |
| `articles[]` | `article_id`, `relation` (`first`, `development`, `same_report`, `related`), `decided_by` (`code`, `model`, `user`) |
| `related[]` | other event ids |
| `entities[]` | `type` (`company`, `commodity`, `sector`, `region`), `key`, `label`, `role`, `evidence` |
| `claims[]` | references: `claim` (number), `article_id`, `kind`, `attribution`, `state`, `reading`, `effect`, `cause`, `metric`, `change`, `happened_on`, `verdict` (`accepted`, `flagged`), `flags` |
| `signals[]` | `family`, `entity`, `metric`, `direction`, `status`, `counted`, `basis`, `via`, `confidence`, `claims[]` |
| `rules_version`, `analyzed_at` | which rules built the signals; newest analysis in it |

**Analysis** (`analyses.body`)

| Field | Content |
|---|---|
| `article_id`, `day` | as in `items` |
| `status` | `analyzed` · `waiting_link` (analysed, a claim has no event yet) · `failed` · `no_text` · `pending` |
| `stale` | the newest attempt read another input or prompt than the answer shown |
| `analyzed_at`, `attempted_at` | UTC; `null` when there is none |
| `article_kind`, `prompt_version`, `schema_version` | of the answer shown |
| `counts` | claims `accepted`, `flagged`, `rejected` |
| `events[]` | the events this article is in |
| `entities[]`, `claims[]`, `signals[]` | as above; `claims` and `signals` only for what is in **no** event (for example a price that only moved) |
| `truncated` | a list was cut at its limit |

A claim is in an event record or in an analysis record, never both. So counting `signals` rows counts no claim twice.

**A record is closed over itself**, also when a list was cut (`truncated`), and both validators refuse one that is not:
every signal has at least one claim, all of them in `claims[]`; its `entity` is in `entities[]` (for `group:…:copper`,
`commodity:copper` is); every claim's article is in the event's `articles[]`; the signal and claim counts match the lists.
Limits: 100 articles, 20 related events, 40 entities, 100 claims, 60 signals, 100 events an analysis.

**Health** (`enrich_syncs.health`): `last_analyzed_at`, `analyzed`, `waiting_link`, `failed`, `no_text`, `pending`,
`not_analyzed`, `paused_until`, `rules_version`, `prompt_version`, `schema_version`.

**Validated entities only.** An entity leaves when the claim supports it, it is settled enough to be counted and its type is
one of the four. Themes, macro items and value chains are not exported. A rejected claim or an opinion is counted in
`counts` and nothing else of it is exported.

## Queries

The frontend has no read API yet (as for `radar.v1`); these are what one would run. `?1` is a bound value.

```sql
-- What moves a commodity, column by column, last 7 days. GROUP BY keeps the columns apart.
SELECT family, direction, count(*) AS signals, max(day) AS newest
FROM signals WHERE entity = 'commodity:copper' AND day >= ?1
GROUP BY family, direction ORDER BY family;

-- The newest events about one entity.
SELECT e.id, e.day, e.confidence, e.body
FROM event_entities x JOIN events e ON e.id = x.event_id
WHERE x.type = 'commodity' AND x.key = 'commodity:copper'
ORDER BY x.day DESC, x.event_id DESC LIMIT 20;

-- A news list with its analysis state. NULL status = not analysed, which is not "neutral".
SELECT i.id, a.status, a.stale
FROM items i LEFT JOIN analyses a ON a.article_id = i.id
ORDER BY i.sort_at DESC, i.id DESC LIMIT 50;

-- Freshness.
SELECT completed_at, window_from, health FROM enrich_syncs
WHERE completed_at IS NOT NULL ORDER BY sync_id DESC LIMIT 1;
```

A signal of `signals` does not carry `claims`; read them from the owner's `body` (`signals[n]`).

## Synchronization

```text
Air: SQLite -> projection -> records that changed -> batches -> /v2/enrichment/* -> D1 -> commit
```

Same Worker, Access service token and database binding as `radar.v1` (its `--init` must have run). Own routes, watermark,
epoch, pause switch, delivery ledger and daily write share.

| Route | Does |
|---|---|
| `GET /v2/enrichment/state` | versions, epoch, `source_id`, watermark, pause, size |
| `GET /v2/enrichment/manifest?kind=events\|analyses&after=` | ids, hashes, days (for `verify` and `repair`), 1,000 a page |
| `POST /v2/enrichment/batches` | `radar.v2`: at most 10 records, 256 KB |
| `POST /v2/enrichment/commit` | `radar.sync.v2`: closes a sync with its counts and health |

| Case | What happens |
|---|---|
| new record | sent |
| correction, reclassification, link removed, newer answer | the record is sent again whole and replaces its index rows; a record that no longer holds is removed as `retracted` |
| left the 90-day window | removed as `expired`; the Worker believes it only if the stored day is old |
| nothing changed | nothing is sent: an unchanged record has the same hash |
| the same batch twice, or a lost answer | recognized by `batch_id`; nothing is written or charged twice |
| interrupted | what was accepted stays recorded; the next run sends the rest; the sync counts as complete only after a commit with `complete: true` |
| cloud database rebuilt | new epoch: everything goes again |
| a removal of a record this database never had | the sender stops: wrong or old database |
| order when a day's limit is short | retractions, then changes (newest day first, analyses before events), then expired |

**Backward compatibility.** No `radar.v1` table, route, contract or ledger row changes. A `radar.v1` reader sees what it saw.
A sender against an old Worker gets 404 and sends nothing; a new Worker without the migration answers 503 `schema` on the
`radar.v2` routes and serves `radar.v1` as before.

**Refusals** beyond `radar.v1`'s: 409 `retraction_limit` (more retractions in a day than 50, or a fifth of the records), 429
`write_budget`, 507 `storage_full` (only removals are taken), 503 `schema`.

**Privacy.** The sender reads the database through an SQLite authorizer that refuses article text and title, every quotation
column, the stored model answer and every portfolio table. The contract has no free-text field.
One fixed query is the exception: it hands the passage of a price observation to the wording check
([`wording.py`](../shared/radar/wording.py)) inside SQLite and gets back only reason codes (`forecast_wording`,
`allegation_wording`), so that a claim stored before that check is classified here as it is in the report. No passage is
kept or sent.

## Cost

**Added Cloudflare cost: $0.** Same Worker and D1 database on Workers Free; over a limit requests fail, nothing is billed.

Measured on local D1 (wrangler 4.177.0) with **synthetic** data: 870 articles, 1,740 events (2.0 an article), one claim an
event. D1's `rows_written` and `rows_read` include index rows.

| Operation | Rows written | Charged by the limits | Rows read |
|---|---|---|---|
| new event | about 16 | 16 | about 42 |
| new analysis | 1.6 | 1.8 | 13 |
| event sent again (correction) | 23 | 30 | 63 |
| event removed | 8.5 | 16 | about 56 |
| analysis removed | 1.8 | 1.8 | about 18 |
| state | 0 | 0 | about 10 |
| manifest page of 1,000 | 0 | 0 | about 1,000 |

**A day at 87 articles** (the charged figure is what the daily limits use; corrections come on top, about 30 rows each):

| | 2.0 events an article | 3.4 events an article |
|---|---|---|
| new records, charged | 3,000 | 5,000 |
| expiry, from day 91 on, charged | 3,000 | 5,000 |
| D1 rows actually written, after day 90 | about 4,600 | about 7,600 |
| rows read | about 20,000 | about 32,000 |
| storage for 90 days | about 122 MB | about 200 MB |

3.4 comes from one production run of 5 articles (STATUS.md, run #2434), so treat it as a warning, not as a rate. The 3.4
column, and both storage figures, are extrapolated: growth was 15.5 KB an article at 2.0 events.

| Limit | Value | Free plan |
|---|---|---|
| Air, `radar.enrich_sync.daily_write_limit` | 12,000 rows | |
| Worker, `ENRICH_DAILY_WRITE_LIMIT` | 15,000 rows | |
| Worker, `DAILY_WRITE_LIMIT`, shared with the news | 25,000 rows | 100,000 written a day |
| Worker, `ENRICH_MAX_DB_BYTES` (whole database, both versions) | 300 MB | 500 MB a database |
| Air, `daily_request_limit` | 400 | 100,000 requests a day |
| D1 queries in one request (most seen: 16) | | 50 |

The news writes about 2,000 rows a day and about as many for expiry, so both fit under 25,000. During a `radar.v1` first fill
or repair (up to 20,000 rows a day) enrichment can be refused and goes the next day. The news (about 21 MB for 90 days at
2.7 KB an item) and enrichment together stay under 300 MB even in the 3.4 column.

## Limitations

- **Not tried on the real Cloudflare:** CPU time against the free 10 ms (the news Worker is already near it at 10 records; a
  `radar.v2` batch holds 5), real D1 row counts, real data.
- **`extract.v3`** (PR #84) is merged and the tests run against it. It has not run on the Air with real answers.
- `stale` compares attempts. An article whose text was recovered but not yet queued again is not marked.
- Themes, macro items and value chains are not exported.
- The projection is rebuilt from the whole window each run. Fine at this size; not measured on the Air.
- A retraction batch counts both tables once a day to set the day's cap.

## Integration

Nothing here is done by this branch. In this order:

1. **D1:** move `src/enrichment/migrations/0002_enrichment.sql` to `cloud/radar-ingest/migrations/` and update the two test
   paths (`tests/radar/export_v2/serve.mjs`, `worker.test.mjs`). Tried: the `radar.v1` tests pass with it there.
2. **Local database:** add `shared/radar/export_v2/ledger.sql` as the next step of `shared/db/migrations.py` (26, after
   `extract.v3`'s step 25); update the latest step in `tests/test_db.py`; point `tests/radar/export_v2/helpers.install_ledger` at it.
3. **Worker:** set `main` in `wrangler.jsonc` to `src/enrichment/entry.js`; upload the new modules; optionally set
   `ENRICH_DAILY_WRITE_LIMIT`, `ENRICH_MAX_DB_BYTES`.
4. **Settings and command:** add `radar.enrich_sync` to `settings.yaml`; add a command in `shared/radar/__main__.py`
   (`sync.sync`, `sync.verify`, `sync.repair`) behind its own `enabled: false` switch.
5. **Schedule:** run it after the `radar.v1` sync, never before.
6. **Records:** STATUS.md and DECISIONS.md.

Before switching on, look at
`uv run python -m shared.radar.export_v2 --out FILE` (reads only, sends nothing) and count events per article for a few days.

**Undo:** set `main` back to `src/index.js`. The new tables can stay or be dropped; the cloud copy is rebuilt from the Air.
The local ledger table is append-only and harmless if unused.

## Tests

```bash
uv run pytest -q tests/radar/export_v2
```

The end-to-end tests run the real Worker code on Node 22.13 or newer with its SQLite; without Node they are skipped.
