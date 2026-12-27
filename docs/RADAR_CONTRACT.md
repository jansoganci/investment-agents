# radar.v1 — the Daily Radar data contract

The shape of what may leave the local database for the private Daily Radar. Separate from the weekly export (schema 7), which
does not change. Code: `shared/radar/contract.py` is the authority; a batch that does not match it exactly is refused.
Plan and phases: [DAILY_RADAR_PLAN.md section 8](DAILY_RADAR_PLAN.md#8-p2--private-feed-approved-architecture).

## Batch

```json
{
  "contract": "radar.v1",
  "batch_id": "32 hex characters, from the content",
  "generated_at": "2026-12-27T18:00:00Z",
  "window": {"days": 90, "from": "2026-09-29", "to": "2026-12-27"},
  "items": [],
  "days": [],
  "remove": {"items": [], "days": []}
}
```

One batch holds 1 to `radar.batch_size` records (25), counting items, days and removals, and about
`radar.sync.max_batch_bytes` of them. Removals travel in their own batches, after items and days.

## Item (one article)

```json
{
  "id": "SHA-256 of the article's exact address, 64 hex characters",
  "source": "emtia",
  "url": "https://www.emtiadefteri.com/ornek-yazi/",
  "title": "Örnek başlık",
  "published_at": "2026-12-26T09:00:00Z",
  "first_seen_at": "2026-12-26T10:00:00Z",
  "day": "2026-12-26",
  "text_status": "full",
  "summary_status": "ready",
  "summary_en": "Copper output rose 3.6% in Chile.",
  "summary_tr": "Şili'de bakır üretimi %3,6 arttı.",
  "tags": ["Bakır"],
  "entities": [{"type": "commodity", "key": "copper", "label": "copper", "us_listed": null}]
}
```

| Field | Rule |
|---|---|
| `id` | stable across runs and machines; the same hash as `eye_urls.url_key` |
| `url` | scheme, host and path only: no query, fragment or user name |
| `title`, `published_at`, `day` | `null` when unknown; an unknown date is never filled in. `day` is the Istanbul date of `published_at` |
| `text_status` | `full` · `cut` (only part of the post was readable) |
| `summary_status` | `ready` (both texts) · `pending` (English only, Turkish not made yet) · `failed` (English only, given up) · `none` (no summary) |
| `tags` | the post's own tags, at most 30 |
| `entities.type` | `company` · `commodity` · `sector` · `region`; `theme` and `macro` are reserved and not written yet |
| `entities.key` | the Counter's key: ticker, or name, commodity, GICS sector. Only confirmed tags and companies |
| `entities.us_listed` | `true` / `false` for a company, else `null` |

Long texts are cut with `…`: title 500, each summary 600, a tag, key or label 100 characters.

## Day (counts, computed in code)

```json
{
  "day": "2026-12-26",
  "items": 2,
  "by_source": [{"source": "emtia", "items": 2}],
  "by_entity": [{"type": "commodity", "key": "copper", "us_listed": null, "items": 2}],
  "scans": [{"source": "emtia", "outcome": "complete", "count": 3}]
}
```

- A day with scans and no posts has `items: 0`. A day with neither has no record: unknown, not zero.
- Empty `scans` means nothing is known about the scans of that day.
- Posts without a publication date are counted under `"day": "unknown"`.
- A post counts once per entity. Daily counts must not be added up into a count of distinct events.

## Window

The last `radar.window_days` (90) Istanbul days, decided by the publication date, or by the day the post was first saved when
the publication date is unknown. A record that falls out is removed from the receiver with `remove`; the local database
keeps everything.

## Delivery rules

- The sender holds, per target, a hash of each record the receiver acknowledged (`radar_deliveries`). Only new, changed and
  expired records are sent. A corrected or recovered article is sent again; an unchanged one never.
- The receiver upserts items by `id` and days by `day`, and removes by the same keys. The same batch twice changes nothing.
- Batches are applied in order. The receiver must not replace a record with one from an older `generated_at`.
- How they travel, and the message that closes a sync (`radar.sync.v1`): [RADAR_SYNC.md](RADAR_SYNC.md).
- A batch is recorded as delivered only after the receiver accepted it.
- The sender refuses to remove a record that age does not explain (the guard against a wrong or empty database).

## Never in a batch

Article bodies · holdings, trades, `in_portfolio`, gold or BES · cards, grades, scores, theses · run errors, logs, prompts ·
credentials, cookies, query strings. The view reads through an SQLite authorizer that allows only the listed columns.

## Later analysis

- Event clustering can reference articles by `id` (many-to-many); no article is rewritten.
- Macro and theme analysis use the reserved entity types; company, sector and commodity keys already match the Counter.
- Direction and impact judgements are separate records keyed by article and entity, with their evidence. They are not fields
  of the article.
- `radar.v1` is closed: a new field or record kind is `radar.v2`, and a receiver rejects a version it does not know.
