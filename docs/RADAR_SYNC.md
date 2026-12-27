# Radar sync — from the Air to the cloud copy (P2.2)

How the Daily Radar leaves the local database. Data shape: [RADAR_CONTRACT.md](RADAR_CONTRACT.md). Architecture and phases:
[DAILY_RADAR_PLAN.md section 8](DAILY_RADAR_PLAN.md#8-p2--private-feed-approved-architecture). Decisions:
[DECISIONS.md](../DECISIONS.md), 2026-12-27.

**State: built and tested on a development machine only (package A). No Cloudflare resource exists, no token exists, nothing
is scheduled, and sync is off (`radar.sync.enabled: false`).**

## Packages

| | Content | Needs | State |
|---|---|---|---|
| A | sync client, ingest Worker, D1 schema, tests | approval | in review |
| B | D1 `radar-dev` and `radar-prod`, two Workers, two host names | A merged, Cloudflare plan confirmed, approval for each resource | not started |
| C | two Access applications (Service Auth only), two service tokens, `.env` on the Mac (dev) and the Air (prod) | B; I enter the secrets | not started |
| D | rehearsal on dev, then the first fill | C, P2.1 deployed on the Air | not started |
| E | Hermes job, one week of watching | D | not started |

Each package starts only when I say so. Reading the news (API and page) is P2.3 and is not part of any of these.

## Flow

```text
Air: SQLite -> radar.v1 view -> changed records -> batches (at most 25, about 200 KB)
  -> HTTPS + Access service token -> radar-ingest Worker -> D1
  -> commit: "that was everything", with scan freshness
```

`python -m shared.radar sync --target dev|prod [--quiet | --init | --verify | --repair]`

1. One sync at a time (`radar-sync.lock`); a second one leaves.
2. `GET /v1/state`: same versions, same database (`source_id`), not paused. Otherwise nothing is sent.
3. Only new, changed and expired records are planned. Removals travel in their own batches, after the rest.
4. A batch is recorded in `radar_deliveries` only after the Worker accepted it. The delivery target is `dev:<epoch>` or
   `prod:<epoch>`, so a rebuilt cloud database receives everything again and no record is erased.
5. `POST /v1/commit` with `complete: true` only when nothing was left. The Worker refuses it if fewer records arrived than
   announced. Until then the sync does not count as complete.

## The Worker

| Route | Does |
|---|---|
| `GET /v1/state` | versions, `epoch`, `source_id`, watermark, paused, rows written today, size, last complete sync |
| `POST /v1/init` | binds an empty copy to one database, once |
| `POST /v1/batches` | one `radar.v1` batch, one transaction |
| `POST /v1/commit` | `radar.sync.v1`: closes a sync |
| `GET /v1/manifest?kind=items\|days&after=` | ids and hashes, 1,000 at a time |

No route returns news. Writes need the header `X-Radar-Source`; a repair also sends `X-Radar-Repair: 1`.

`radar.sync.v1`:

```json
{"contract": "radar.sync.v1", "sync_id": "2026-12-27T18:00:00Z", "complete": true,
 "window": {"days": 90, "from": "2026-09-29", "to": "2026-12-27"}, "batches": 3, "records": 51,
 "health": {"sources": [{"source": "emtia", "last_scan_at": "2026-12-27T17:00:00Z", "outcome": "complete"}],
            "pending_translations": 0}}
```

| Refusal | Meaning |
|---|---|
| 401 `unauthorized` | no valid token of the one service |
| 404 `not_found` | unknown route or another host name |
| 409 `not_initialised`, `wrong_source` | the copy belongs to no database, or to another one |
| 409 `stale`, `clock`, `window` | older than what arrived before; a clock or window that does not fit |
| 409 `removal_refused` | a removal that age does not explain |
| 409 `incomplete` | a commit that announces more than arrived |
| 413, 422 | too large; not exactly `radar.v1` or `radar.sync.v1` |
| 423 `paused` | switched off |
| 429 `write_budget`, `d1_quota` | a daily limit: the sender waits for the next day |
| 507 `storage_full` | above the size limit: only removals are taken |
| 503 `config` | a setting is missing: everything is refused |

## Limits

| Where | Limit | When reached |
|---|---|---|
| Air | 20,000 expected rows and 500 batches a UTC day | the rest goes the next day |
| Worker | 25,000 rows a day written by batches, counted from D1's own figures (a commit's few rows are not counted) | 429 |
| Worker | 350 MB database | new records refused, removals accepted |
| Worker | 256 KB a request, 25 records | refused |
| Worker | `meta.paused` other than `0` | every write refused |

The Air settings are in `settings.yaml` (`radar.sync`). The Worker variables are `DAILY_WRITE_LIMIT`, `MAX_DB_BYTES` and
`WINDOW_DAYS` (defaults 25000, 350000000, 90). `WINDOW_DAYS` and `radar.window_days` must be changed together.

**Capacity, estimate:** about 10 rows a new article. At 87 articles a day this is about 2,000 rows a day, and a full 90-day
first fill (about 80,000) takes about 5 days. These caps are comfortable at three times today's volume and **too small at ten
times** (about 20,000 a day from ordinary work): raise them deliberately then, still under the free 100,000 for the whole account.

**Cloudflare costs $0.** The plan of the account is UNKNOWN, so the design assumes the free limits. On a paid plan the platform
would not stop an overrun; the limits above would be the only guard.

## Security

- No Cloudflare administration token on the Air. Writing needs one Access service token; the Worker checks Access's signed
  token again (team, audience, expiry, and that it is that one service). A missing setting refuses everything.
- `workers_dev` and preview URLs are off; another host name is refused.
- The token is read from `RADAR_ACCESS_CLIENT_ID` and `RADAR_ACCESS_CLIENT_SECRET` in `.env`. It is never printed, logged or
  sent anywhere but the receiver; redirects are not followed, so a sign-in page never gets it.
- The Worker logs no request and no content.
- Never sent: holdings, trades, personal finance, article bodies, AI prompts or answers, cookies, keys, error texts.
- Rotation: make a new token, allow it, change `.env` and `ACCESS_CLIENT_ID`, delete the old one.
  `radar.sync.token_expires` warns from 30 days before the last day.

## When something goes wrong

| Case | What happens |
|---|---|
| Air off, Cloudflare down | the cloud keeps the last data; P2.3 must show it as old. A scheduled run (`--quiet`) reports the third failure in a row |
| A quota or limit | stops until the next day with a message |
| Crash, lost answer, batch twice | what was not recorded is sent again; the same record writes nothing |
| Two syncs | the second leaves |
| An old batch late | 409 `stale`; a record is never replaced by an older one |
| A restored backup | changed records go again; what only the cloud has stays until `--verify` shows it and `--repair` removes it, at most 1 in 20 a day |
| Wrong or empty database | no `source_id`, or another one: nothing is sent; `--init` refuses a database without news |
| Cloud database rebuilt | new `epoch`: `--init`, then everything is sent again |
| A record the Worker refuses (422) | the sync stops and says so; nothing is skipped |
| Expired or wrong token | 401 at once; no retry |

`--verify` compares the hashes stored when each record was written with what was recorded as delivered. It does not read the
cloud rows again, so a row changed by hand in D1 is not seen.

## What package A shows, and what it does not

The tests run the Worker on Node with Node's SQLite standing in for D1 and a key made in the test standing in for Access.

Checked once by hand on 2026-12-27 in Cloudflare's local emulator (`wrangler` 4.177.0, workerd, local D1, 435 made-up posts;
not part of the test suite): the migration applies; the client's first sync and `--verify` match; D1 counted 4,392 written rows,
10.1 a post, against an estimate of 4,414; a second sync wrote nothing; a batch that failed half way was rolled back;
`wrangler deploy --dry-run` accepts `wrangler.jsonc`.

Package D still has to measure or confirm on the development resources:

- the real D1's `rows_written` and size;
- CPU time per request against the free 10 ms (the emulator does not limit it);
- Access's real token fields for a service token (`common_name`), and that anonymous requests never reach the Worker;
- the host names and the deployment itself.

## Tests

`uv run pytest -q tests/radar`. The Worker's own tests (`cloud/radar-ingest/test/`) and the client's end-to-end tests run
inside pytest when Node 22.13 or newer is installed, and are **skipped** without it. They need no package, no account and no
network. The contract cases in `tests/radar/fixtures/contract_cases.json` are read by both sides.

## Rollback

Package A: revert the pull request; no database step was added and the local database is only read, apart from delivery
records and one `settings` row written by `--init` (neither exists until sync is switched on). Later: switch
`radar.sync.enabled` off and set `meta.paused`; the D1 copy can be deleted and rebuilt at any time.
