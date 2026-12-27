# Radar read API and page (P2.3a, technical design)

2026-12-27 · Approved; P2.3b and P2.3c built in [decision-desk#95](https://github.com/jansoganci/decision-desk/pull/95) (merged
and deployed 2026-12-27, no D1 binding, never run on real data). Design reference: the approved prototype `Piyasa-Radari-Gunluk.html` (private; not in
Git, it holds article text). Data: [RADAR_CONTRACT.md](RADAR_CONTRACT.md) · cloud copy: [RADAR_SYNC.md](RADAR_SYNC.md) · plan:
[DAILY_RADAR_PLAN.md](DAILY_RADAR_PLAN.md).

## Decision in one line

The prototype computes every number on the daily screens from a list of posts. The page keeps that: the API returns the posts
of the chosen days, and the browser counts, filters, searches and drills down. A number and its list cannot disagree, the daily
screens do not need the `days` records, and the Worker side stays small.

## Component map

Status: **ready** (data is in D1) · **partial** (a substitute is shown) · **missing** (needs new backend work).

### Shell (all tabs)

| Component | Data | Status |
|---|---|---|
| Header, navigation | the site's own frame (`site/kabuk.js`), not the prototype's | ready |
| Tabs: Günlük radar, Haber akışı, Trendler, Şirket keşfi, Sistem sağlığı | the last three exist in `/agents/`; add the first two | ready |
| Stamp: source, date range | posts, `status` | ready |
| "Ön sayım / Arşiv örneği" | replaced by the last completed sync and a stale warning | ready |

### Günlük radar

| Component | Data | Status |
|---|---|---|
| Chips: day, day, "İki gün" | the two newest days with posts (`status.latest_days`) | ready |
| Filter "Tüm yönler" | direction | missing |
| Search "Konu, şirket, metin veya ID" | the loaded posts; Turkish folding as `aramaMetni` in `site/sirket.js` | ready |
| Total "Haber" | distinct posts | ready |
| Total "Olay grubu" | event grouping | missing |
| Total "Ana konu" | distinct commodity keys | ready |
| Total "Tarama kaydı" | scan counts of the days (`days`) | partial: known since 2026-12-26 |
| Topic list: Konu, Haber | `entities` of type `commodity`, Turkish names from `EMTIA` in `site/agents/radar.js` | ready |
| Topic list: Olay, Yönler | events, direction | missing |
| Panel title, "Haber akışında ara" | the chosen topic | ready |
| Panel: direction legend and groups | direction | missing |
| Panel: conflicting reports note | events and conflict detection | missing |
| Panel: "Aynı olaya ait N ek haber" | events | missing |
| Post card: text | `summary_tr`; until then the post's Turkish title | partial: no Turkish summary yet |
| Post card: `#ID` | first 6 characters of `id` | partial: not the local article number |
| Post card: source, date, companies | `source`, `day`, `company` entities | ready |
| Post card: original link and first-seen time | `url`, `first_seen_at` (the prototype says they were missing) | ready |
| Footer hint | rewritten to say what is counted and what is not known | ready |

**Main topic.** The prototype gives each post one topic. Real posts can name several: of 1,940 posts, 1,772 (91%) have a
commodity and only 69 of those have more than one. So the list counts commodity entities, a post with two counts in both, and
posts without a commodity are listed under "Diğer" so that none disappears.

### Haber akışı

| Component | Data | Status |
|---|---|---|
| Same chips, search, totals | as above | ready |
| Direction filter | direction | missing |
| Days with "N haber", post cards | posts grouped by `day` | ready, card text as above |

Posts with no publication date get their own group "Tarihi bilinmiyor" (none today).

### Trendler and Şirket keşfi

Already live from the weekly export (decision-desk PR #90, built from the same design). No API work, no change planned. Not
compared pixel by pixel.

### Sistem sağlığı

| Component | Data | Status |
|---|---|---|
| Per day and source: post count | `days` | ready after the first fill |
| "1./2./3. tarama" | only counts per outcome; no slot, because the schedule does not pass `--scheduled --slot` | partial: shown as "?" (the prototype already does) |
| Dragonomi row | the source is off | "veri yok" |
| Prototype check box, error simulation | prototype only | not built |

The scan history is added to the existing health tab; its weekly blocks stay.

### Visual design

Layout, components, sizes and phone behaviour (list first, then detail with a back button) follow the prototype. Colours,
light/dark theme and frame are the site's, as decided for the Radar page on 2026-12-26.

Missing parts keep their place: the column, total or control stays, shows "—" or is disabled, and one line says it is not
available yet. Unknown is never shown as "Nötr" or zero.

## Read API `radar.read.v1`

Pages Functions in decision-desk, under `/api/radar/`. `GET` only, `SELECT` only.

Every answer: `{"contract": "radar.read.v1", "as_of": "…Z" | null, "incomplete": true | false, …}`. `as_of` is the last
completed sync; `null` until the first fill is done. `incomplete` is true while a newer sync has written but not completed.

| Route | Parameters | Returns | D1 rows read |
|---|---|---|---|
| `status` | none | `latest_days` (two newest days with posts), `window`, `sources` (last scan per source), `sources_as_of`, `undated`, `pending_translations` | about 10 |
| `posts` | `from`, `to` (at most 7 days), or `day=unknown`; `cursor`; `limit` (at most 200) | `posts`, `next` | one per post |
| `days` | `from`, `to` (at most 90 days; default 14) | the stored day records | one per day |

A post is the `radar.v1` item with nothing added: `id, source, url, title, published_at, first_seen_at, day, text_status,
summary_status, summary_en, summary_tr, tags, entities`. Order: `day`, `sort_at`, `id`, newest first (index `items_day`).

Errors: `400 bad_request` · `401 unauthorized` · `404 not_found` · `405 method_not_allowed` · `503 unavailable` (a setting or the database missing, unknown schema version, a
quota). A non-JSON answer means an expired Access session or an exhausted free limit; the page says so and keeps no half data.

Later fields (event, direction) are added, never renamed; absent means unknown. A breaking change is `radar.read.v2`.

**Security.** The function checks the Access token (signature, audience of the `karar` application, issuer, expiry, a
signed-in e-mail) and refuses when it cannot. No CORS. `Cache-Control: private, max-age=60`. The D1 binding (`radar-prod`) exists on production
only; D1 has no read-only binding, so a test keeps the code free of writes. Previews have no database and use a made-up sample.

### Two kinds of freshness

The page shows the last **scan** (`sources`, as of `sources_as_of`, the newest commit) and the last **sync** (`as_of`)
separately. It warns when the expected pass (07:00, 13:00, 20:00; a constant in `gunluk.js` that must follow `hours.eye`) is
not in the data, or the latest one failed, was partial or was still running. A day without posts is written as "scanned, no
post" or "no successful scan"; a day with no scan record at all is "possibly missed", never zero. Day records are not judged
before the first fill completes or while a sync is incomplete.

## Free-limit budget ($0)

| Measure | Value |
|---|---|
| Posts per day | 84 on average, 177 at most (22 days) |
| One record as JSON | about 1.1 KB; two days: about 200–400 KB before compression |
| Rows read to open the daily screen | about 200–400 |
| 100 opens a day | under 50,000 rows (target: under 500,000; free limit: 5,000,000 for the whole account) |
| Database at full 90-day window | about 15 MB (limit 500 MB) |

CPU limit is 10 ms a request. `tags` and `entities` are stored as JSON text and are written into the answer without being
parsed. CPU of `posts` is measured before going live; if it is too high the page asks for 100 posts at a time.

## Missing backend capabilities

| Capability | Where it is built | Data | AI cost |
|---|---|---|---|
| Turkish summaries | built (`radar.translation`, off) | `summary_tr` | yes, ceiling $10 a month |
| Event grouping, repeats, conflicts | the Air, with review | new event records, `radar.v2` | yes |
| Direction per topic and horizon, with evidence | the Air, with review | new judgement records, `radar.v2` | yes |
| Macro and themes | tagging on the Air | entity types `macro`, `theme`: already accepted by contract and receiver | yes |
| Scan slot and retry times | schedule flags, then day records | `radar.v2` | no |
| Sectors and companies | exists | `sector`, `company` entities | no |

Cloudflare stays at $0: these add rows, not products. AI spend stays inside `budget.ai_monthly_max_usd`. Each needs its own
design and approval.

## Before going live

1. The first fill is complete (the `days` records are sent last).
2. A scheduled sync runs ([package E](RADAR_SYNC.md#scheduled-sync-package-e)); without it the page is stale at once.
   Records per batch are 5, from the measured CPU. The page warns when the last completed sync is older than 14 hours.
3. Ingest CPU is acceptable ([RADAR_SYNC.md](RADAR_SYNC.md#first-fill)).

## Phases

| Phase | Content |
|---|---|
| P2.3b | the three functions, tests on a local D1 stand-in, the production binding |
| P2.3c | Günlük radar and Haber akışı (`site/agents/gunluk.js`; the weekly code is not touched), sample data, 390 px and desktop |
| P2.3d | live check on phone and desktop, stale warning, rows and CPU measured |
| later | Turkish summaries · events and direction · macro and themes · scan slots, each on its own approval |

`/agents/` opens on Günlük radar when the daily data answers and holds a day; otherwise on Trendler, as before. `#/trend`,
`#/kesif` and `#/saglik` keep working.

**As built, beyond the design:** the newest day is chosen on opening (the prototype chose the first); the code is in
`sunucu/radar-api.js`, `functions/api/radar/` and `site/agents/gunluk.js`, with `analiz.js` routing to it. The settings the
function needs: D1 binding `RADAR_DB`, variables `ACCESS_TEAM_DOMAIN` and `ACCESS_AUD`.
