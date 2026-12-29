# Daily Radar E1a — extraction and events (shadow mode)

What a new article says, as checked claims grouped into events. **Everything stays in the local database:** nothing is
published, no page reads it, and no stock score, card or rule of any agent changes. Approved 2026-12-27 (`DECISIONS.md`).

```text
new article (full text on the Air)
  -> one question per batch: claims with verbatim quotes          extract.py
  -> code: quote, numbers, vocabulary, advice, mentions, names     checks.py, mention.py, entities.py
  -> code: candidate events -> only then one question per run      events.py
  -> code: drivers -> directional impacts, status, confidence    impacts.py (computed when read, not stored)
  -> local tables -> report                                      report.py
```

**The model points, code reads.** The model names a passage and a category. Code checks the passage, makes the entity keys,
derives price pressure, sets confidence and counts.

## Switches

| `radar.enrich` | Meaning |
|---|---|
| `enabled: false` | nothing is asked |
| `executor: none` | nothing is asked. `codex` = the [ChatGPT subscription](RADAR_CODEX.md) (gated off); `api` = the paid API (`models.extract`, one entry) |
| `since: null` | no article is taken by itself; only the ones named with `--ids` |

All three must be set on purpose before anything is sent. A run never moves from one executor to another.

```bash
uv run python -m shared.radar enrich --dry
```

```bash
uv run python -m shared.radar enrich --ids FILE
```

```bash
uv run python -m shared.radar enrich-report --days 7
```

```bash
uv run python -m shared.radar enrich-eval --labels FILE
```

```bash
uv run python -m shared.radar enrich-replay
```

```bash
uv run python -m shared.radar enrich-report --review
```

`enrich-replay` runs today's checks, keys and event rules over the answers already stored, in a copy in memory
(`replay.py`). No model and no SEC call, and the database is only read: stored claims keep their old verdicts. It prints the
verdicts, reasons, events, confirmed directional counts and changed claims, stored against replayed. A directional count is one
(entity, metric, direction) that is counted, as events (and as claims); the stored side is counted with the first rules, which
counted every usable claim. Where a "same event?" question would be needed, two
claims that were in one event join again and any other pair stays apart.

`enrich-report` also takes `--article ID`, `--event ID` or `--review [--all]` (the
[review list](RADAR_EXTRACT_V3.md#4-unknown-and-ambiguous-names)); `enrich-map` keeps a decision about a name. Nothing is
scheduled.

## Limits of a run

```bash
uv run python -m shared.radar enrich --ids FILE --limit 5 --max-calls 6
```

- **Scope:** with `--ids` or `--limit` the run is about its own articles only, in extraction and in event linking. Claims of
  other articles that still wait for linking stay waiting, so a small evaluation causes no call for the backlog. (A linking
  question may still quote an earlier event it is compared with.)
- **Articles:** `--limit` (never above `per_run_max`).
- **Model calls:** `max_calls_per_run` (30), extraction and linking together. `--max-calls` can only lower it. Every attempt
  counts; what is left over waits and loses no try.

## Executors: money and quota

`shared/radar/executor.py` is the only place that knows a provider. An executor is *paid* or *subscription*.

- **Paid:** the worst case of a call is set aside against `radar.ai.monthly_max_usd` (10 $, one ceiling for all of Radar's AI,
  inside the program's 30 $) before the call, then corrected to the real cost. No price, no call. OpenRouter is refused.
- **Subscription** ([Codex CLI](RADAR_CODEX.md), tested with mocks, gated off): no dollars are booked. When it raises `QuotaExhausted`, the try is given
  back, a row in `radar_ai_pauses` holds the executor until the reset time (or `quota_wait_hours`), and a later run takes the
  work up. It never turns into a paid call.

## The extraction contract

`extract.v4` is what a new run asks. What it adds (whose measure, movement, product, market, scoped rows) is in
[RADAR_EXTRACT_V4.md](RADAR_EXTRACT_V4.md); the mention checks, names, classes, events and evaluation it builds on are in
[RADAR_EXTRACT_V3.md](RADAR_EXTRACT_V3.md). Answers stored under `extract.v2` and `v3` are still read; `v2` keeps its own rules (the
sections below marked `v2`).

Vocabularies, the prompt and the strict JSON schema are in `shared/radar/extract.py`. A batch of `batch_size` articles (and
about `batch_max_chars`), each with title and text up to `max_input_chars` (a longer one is cut and its claims flagged). A post
with no readable text is recorded as `not_attempted`. An article with the same input is never asked twice; a new prompt or
schema version takes it again only when named with `--ids`. A recovered article has a new input and is taken again. Three
tries, 20 hours apart, a failed article alone. Named articles stay in `radar_queue` until answered.

## Failures: whose fault

| What failed | Row | Try used | Next |
|---|---|---|---|
| provider or machine (timeout, CLI or API error) | `interrupted` · `infrastructure` | no | the run stops; the same batch next run |
| the same article twice in a row like that | as above | no | asked alone, after the others; after three, only every 20 hours |
| a whole batch gave nothing usable (`bad_json`, `bad_schema`, cut answer, the model acted) | `interrupted` · `batch_…` | no | its articles are asked alone |
| the same, for an article that was alone | `failed` | yes | 20 hours later |
| one article's entry in a good answer | `failed` | yes | 20 hours later, alone |

A call that was made still counts against the run's and the day's limits.

## Code checks

| Reason | Test | Effect |
|---|---|---|
| `bad_json`, `bad_schema` | the answer is not the asked object | see "Failures: whose fault" |
| `bad_schema` on one entry | a missing or extra field, a value outside its list | that article's try fails; the others are kept |
| `not_answered` | the batch's answer has no entry for the article | that article's try fails |
| `quote_missing`, `quote_length` | the quote is in the text, 20–300 characters | rejected |
| `value_not_in_quote` | `value_text` and its numbers are in the quote | rejected |
| `advice` | an order to trade in the quote | rejected |
| `too_many_claims` | over 8 (25 for a bulletin) | rejected |
| `company_not_named` (`v2`) | the post does not name the company | company dropped, claim flagged |
| `entity_not_named` (`v2`) | the post does not name the commodity, region or sector (`aliases.py`) | flagged, not counted for it |
| `entity_not_local` (`v2`) | the post names it, but not in or clearly around the passage (below) | flagged, not counted for it |
| `mention_missing`, `mention_not_found`, `mention_not_local` | the words the model says name it are absent, not in the post, or not in or beside the passage | flagged, not counted for it |
| `mention_contradicts`, `quote_names_other` | a frozen table says those words, or the passage, are about another asset (veto) | flagged, not counted for it |
| `mention_unverified`, `company_ambiguous`, `company_longer_name`, `entity_unlisted` | the name is not settled ([policy](RADAR_EXTRACT_V3.md#4-unknown-and-ambiguous-names)) | flagged, not counted for it |
| `effect_without_change` (`v4`) | an effect on something said to continue or stay unchanged | effect dropped, flagged |
| `company_includes_facility` (`v4`) | the company name is a known company plus the claim's mine or plant | flagged, not counted for it |
| `reference_competing`, `reference_type` (`v4`) | a name written elsewhere when another one could be meant, or words that point to another kind ([linking](RADAR_EXTRACT_V4.md#4-linking-a-claim-to-a-name-written-elsewhere)) | flagged, not counted for it |
| `date_implausible` | after the post or more than a year before | date cleared, flagged |
| `change_word_mismatch` | the verb about the subject (or, for a driver, the metric) moves the other way or says flat | flagged, no impact |
| `change_negated` | that verb is negated ("üretim durmadı") | flagged, no impact |
| `effect_change_mismatch` | `effect` and `change` contradict each other | flagged, no impact |
| `forecast_wording` | said to have happened, worded as expected, possible or future (not an adjective such as "koklaşabilir kömür") | flagged, counted as a forecast |
| `allegation_wording` | said as fact, worded as a claim or rumour | flagged, counted as an allegation |
| `capacity_wording` | a volume claim whose passage is about capacity (MW, GW, "kapasite") | flagged, kept apart as capacity |
| `input_cut` | the text was cut before sending | flagged |

**A seen price move** (`kind: observation`, `metric: price`, said as fact) gets `forecast_wording` when the move itself is put
ahead ("yükselecek", "yükselebilir", "yükselmesi bekleniyor") and no done move is reported in the clause about the same
asset ("nikel düştü, bakır yükselecek" is a forecast for copper), and `allegation_wording` when it is
worded as a rumour. A mentioned expectation ("faiz indirimi beklentisiyle yükseldi") changes nothing. `impacts.status` and
`confidence` also read this wording when they are asked, so claims stored before the check are read the same way; the on/off
comparison of `enrich-eval` therefore does not measure this one rule.

**Names, `v2`** (`aliases.py`): an English name is matched to its Turkish words, whole words with Turkish endings only ("bakırda",
"çeliğin"; not "altında" for gold or "borsada" for boron). A country needs its capital letter. A name missing from the table
is flagged, never passed; add it there. Synonyms give one key ("oil" and "crude oil"), the one your tags already use.

**Where a name is supported, `v2`** (`evidence.py`), for commodities, regions, sectors and companies; kept per subject as `evidence`:

| `evidence` | When |
|---|---|
| `quote` | the passage names it. In a passage about several assets, not when the claim's metric (or the stoppage) is in another one's clause |
| `context` | the passage names none of its kind, and the nearest sentence that names any (its own, then two before, same paragraph) names only this one |
| `topic` | nothing nearby names any, the title or a tag names it and the whole post names no other; never in a bulletin |
| none | anything else: the entity stays on the claim for review, gives no counted direction and brings no claims together in an event |

A claim stored before this rule has no `evidence`. It counts as before unless it was flagged `entity_not_named`;
`enrich-replay` shows what the rule would say about it.

**Not checkable by code:** whether `effect` and `change` mean what the passage says beyond the verbs above, causality, whether two posts are one event,
and whether the report is true. With one publisher nothing is independently confirmed. These are for the evaluation.

## Entity keys

`commodity:copper` · `company:sec:<CIK>` · `company:<EXCHANGE>:<SYMBOL>` · `company:us:<TICKER>` (SEC not reachable) ·
`company:name:<slug>` · `region:` `sector:` `theme:` `macro:` `chain:` + slug. Made from my confirmed tags and SEC's list; the
model is never asked for a ticker. A theme, macro topic or chain outside its short list is kept with `counted: false`.

## Events

An event is one real-world development. Its title is the first article's Turkish headline; its id never changes. Only accepted
or flagged `driver` and `statement` claims (not opinions) form events: a price that only moved does not.

- **Supporting statements:** a statement with no effect and no named asset or policy opens no event and causes no question.
  Code puts it under the event of its own post that shares its asset, when exactly one does; otherwise it stays a claim.

`extract.v3` claims are grouped by their development and compared in one question per run:
[design](RADAR_EXTRACT_V3.md#6-events). The claims of `v2` answers keep these rules:

- **Candidates:** events with a post at most 14 days away that share the named asset or policy, or a company and the effect
  family, or a commodity, a country and the effect family or cause, or (same post, not a bulletin) a commodity or company.
  At most 5. An anchor is compared without words such as "mine" or "project"; a few straits and canals in either language.
- **No candidate:** new event, no question. **Same asset, at most 2 days, two equal numbers:** `same_report`, no question.
- **Same post** (not a bulletin), same commodity or company, country and effect, nothing that tells them apart (anchor,
  cause), and only one such event: `same_report`, no question.
- **Otherwise** one question: `same_report`, `development` (both join), `related` (linked, not merged), `different`. An
  unusable answer means a new event. If the question cannot be asked, the claim waits.

A wrong link is corrected by a new row in `radar_event_claims` (`decided_by = user`, `relation = removed`), never by an edit.
There is no command for it yet.

## Impact rules (`impacts.py`, rules version 4)

| Reported driver | Price pressure |
|---|---|
| `supply_down`, `inventory_down`, `demand_up` | `positive` |
| `supply_up`, `inventory_up`, `demand_down` | `negative` |
| anything else | none |

| `basis` | Meaning | Counted |
|---|---|---|
| `reported` | the post states the metric and how it moved | yes |
| `observed` | a commodity price move the post saw (`v3` claims only) | yes |
| `rule` | the table above; `via` says `supply`, `demand` or `inventory` | yes |
| `hypothesis` | for groups only: producers and users of a commodity | no |

A commodity's price signals are kept in [separate columns](RADAR_EXTRACT_V3.md#5-claim-classes-and-price-columns) and are
never put into one direction.

Every row also has a **status**. Only `confirmed` rows are counted and give a hypothesis; the others are kept and shown apart:

| `status` | When (first that fits) |
|---|---|
| `unsupported` | the entity has no `evidence` in the claim's passage |
| `unlisted`, `unverified` | the name is in no list, or a company is not settled |
| `hypothesis` | `v4`: the subject is only `exposed` (a subject only named, `context`, gets no row) |
| `narrow` | `v4`: about a subtype, input or derivative of the commodity (shown last in this table's order) |
| `hypothesis` | `v3`: the model concluded it, the post does not say it |
| `allegation` | said or worded as one |
| `forecast` | said or worded as expected |
| `capacity` | about capacity, not a volume (`v3`: also `metric: capacity`) |
| `planned` | `state` is planned or proposed |
| `confirmed` | a `fact` that `happened` |
| `unconfirmed` | the claim does not say it happened |

A claim whose words contradict its direction gives no row. No margin is derived from an input's price. Both signs → `mixed`; nothing → `unknown`; `neutral` only when a post reports no
change. Confidence: **high** primary source, happened, no flag; **medium** named secondary source or planned; **low**
unattributed, forecast, allegation, flagged, hypothesis.

## Data (database step 23, append-only)

`radar_enrichments` (one row per step; `started`, `ok`, `failed`, `not_sent`, `interrupted`, `not_attempted`) ·
`radar_claims` · `radar_events` · `radar_event_claims` · `radar_ai_pauses`. The published view cannot read them.
Step 24 adds `radar_queue` and `radar_executor_calls`. `radar_reviews` from the design is not created: nothing writes it
yet.

## Evaluation (E1b, needs its own approval)

Labels are a JSON file in the data folder, never in git (format in `shared/radar/evaluate.py`). Pass marks: rejected ≤ 10 %,
`effect` right ≥ 85 %, opposite price direction ≤ 3 %, `price_only` precision and recall ≥ 90 %, false merges ≤ 2 %, missed
links ≤ 20 %, unnamed companies 0, projected cost ≤ 9 $ a month.

## Not verified

Quality on Turkish commodity text, real article length and token use, and the model's behaviour with this prompt: no real call
has been made. The tests use a fake model.

## Rollback

`enabled: false`. To remove the code, revert it but keep steps 23 and 24 in `migrations.py`. Pulling is migrating.
