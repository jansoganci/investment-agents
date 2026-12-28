# Daily Radar E1a — `extract.v3` technical design

**State: design only, approved 2026-12-28 (`DECISIONS.md`). No code, schema, setting or database has changed.** What runs
today is `extract.v2` ([RADAR_ENRICHMENT.md](RADAR_ENRICHMENT.md)). Labeling: [radar_eval/LABELING.md](radar_eval/LABELING.md) ·
synthetic examples: [radar_eval/synthetic_examples.json](radar_eval/synthetic_examples.json).

**Idea.** `v2` asks the model for an English name and code looks for it again in Turkish text, so code grew linguistic rules.
`v3` asks the model to **point at the words it read**; code checks that those words are there, and where.

```text
model: claim · quote · original mention · canonical English name · context sentence · development id
code:  schema · quote and mention exist · where · numbers, dates, advice · vetoes · direction table · counting · audit
me:    review of unlisted names and unverified pairs · labels
```

Deferred: a second AI reviewer. It is reconsidered only if the gates below fail.

## 1. Freeze

`aliases.py`, `wording.py`, `evidence.py`, the anchor noise words and the place table get **no new rule**. A bug that counts a
wrong signal may still be fixed, with a test. They keep serving `v2` claims and `enrich-replay`. For `v3` they can only
**veto** (lower a claim), never support one, and every veto is measured (section 8.4) before it is kept or removed.

## 2. Contract changes

`PROMPT_VERSION = 3`, `SCHEMA_VERSION = 3`. Everything in `v2` stays; these are added. Every field is present in every
answer, `null` where it does not apply (the strict-schema rule of the executor).

| Where | Field | Meaning |
|---|---|---|
| subject | `canonical` (replaces `name`) | normalized English name, singular, lower case for a commodity |
| subject | `mention` | the words of the post that name it, copied exactly. A proper noun without the ending after its apostrophe ("Şili" from "Şili'de"); a common noun as the whole word ("Bakırda") |
| subject | `context_quote` | the sentence holding the mention, verbatim, when the mention is not inside `quote`; same paragraph as the quote; else `null` |
| claim | `development` | `d1`, `d2`, … : claims of **one post** about the same real-world development share it |
| claim | `reading` | `stated` (the post says it) or `inferred` (the model concluded it) |
| claim | `cause_quote` | the passage that states the cause, when `cause` is set and it is not inside `quote` |
| claim | `metric` | gains `capacity` |

Prompt changes, in words: give the mention and never invent one; if no commodity of the list fits, **write your own English
name and never pick the nearest**; report what the post says and mark anything concluded `inferred`; do not add hypotheses the
post does not contain. The list of canonical commodity, region and sector names is printed in the prompt.

```json
{"type": "commodity", "canonical": "copper", "mention": "bakır",
 "context_quote": "Şili'de bakır piyasasının gözü Örnek sahasında.", "role": "direct"}
```

## 3. Code checks

`m` = mention, both sides normalized by `checks.plain`. **Whole words:** `m` may not continue into a letter or digit on either
side; an apostrophe is a boundary ("altın" is not found in "altında").

| Step | Test | `evidence` | Counted |
|---|---|---|---|
| 1 | `m` in the quote | `quote` | yes |
| 2 | `context_quote` is in the post, in the paragraph of the quote, and holds `m` | `context` | yes |
| 3 | `m` only in the title, and the post is not a bulletin | none, `seen: title` | **no**; measured apart |
| 4 | otherwise (`mention: null` included) | none | no |

New reasons (claim `flagged`, entity kept for review): `mention_missing`, `mention_not_found`, `mention_not_local`.

**Vetoes** (frozen tables, no new rule):

| Reason | Test |
|---|---|
| `mention_contradicts` | the mention is a known name of **another** asset of that type ("nikel" given as copper) |
| `quote_names_other` | the quote names another asset of that type and not this one |

`natural gas` / `lng` and `coking coal` / `coal` do not contradict each other (`evidence.RELATED`).

**Companies.** The mention and the canonical name must be close (`names_close`) or be joined by a confirmed tag; else
`mention_unverified`, not counted. A wrong company is the most harmful mapping. The key still comes from tags and SEC's list;
the model is never asked for a ticker.

**Unchanged, deterministic:** quote exists and its length, `value_not_in_quote`, numbers and units, `happened_on` window,
advice, claim count, `effect_change_mismatch` (two fields of the answer, no language involved), the direction table, combining
and confidence.

## 4. Unknown entities

`canonical` is free text in the schema, on purpose: a closed `enum` would force the model to choose a wrong one. **Code**
decides whether a name is listed.

- Listed (the table's canonical and English synonyms, or a confirmed tag's `maps_to`): key `commodity:<name>`, as today.
- Unlisted: key `commodity:unlisted:<slug>` (same for region and sector), `listed: false`, `counted: false`. Never merged into a
  listed key, never used to count or to bring claims together.
- Review: `enrich-report --unlisted` lists them with mention and article. Accepting one is a confirmed tag with `maps_to`, the
  way tags work today; only answers stored or replayed after that use it. Old rows are not rewritten.

Suffix forms make every "mention → name" pair new, so **no approval per pair** is asked: listed commodities count by default
once the checks and vetoes pass. (This replaces the "approve each new pair" idea of the earlier discussion.)

## 5. Claim classes

| Class | Rule (first that fits) | Counted |
|---|---|---|
| `unsupported` / `unlisted` | no evidence, a veto, or an unlisted name | no |
| `hypothesis` | `reading: inferred`, and every producer/user group row made by code | no |
| `allegation` | `attribution: allegation` | no |
| `forecast` | `attribution` or `state` is `forecast` | no |
| `capacity` | `metric: capacity` | no |
| `planned` | `state` planned or proposed | no |
| `confirmed` | `attribution: fact` and `state: happened` | yes |
| `unconfirmed` | anything else | no |

The frozen wording signals (`forecast_wording`, `allegation_wording`, `capacity_wording`, `change_word_mismatch`,
`change_negated`) stay on for `v3` as downgrades until section 8.4 says otherwise.

**Open decision (owner).** Today a `confirmed` price direction puts together two different things: a movement the post
**reports** (`basis: reported`) and pressure code **derives** from a driver (`basis: rule`, e.g. supply down → positive). The
second is an economic inference. Recommendation: keep counting both, but from `v3` never show them as one number — "price
moved" and "pressure from drivers" stay two columns. The alternative is to count only `reported`.

## 6. Events

- **Within a post:** claims with the same `development` id join one event (`decided_by = model`). No extra call. A claim whose
  entity is unsupported does not bring events together.
- **Across posts:** code retrieves broadly — same listed commodity or company, or same anchor, within 14 days; family and
  country no longer filter; at most 5 candidates per development.
- **One question per run** holds all new developments and their candidates (split only by size): the answer gives, per new
  development, a candidate or none and `same_report` / `development` / `related` / `different`. Today it is one call per claim.
- `radar_event_claims` and its corrections stay as they are.

## 7. Storage and backward compatibility

- **Database step 25:** `ALTER TABLE radar_claims ADD COLUMN development TEXT`, `… reading TEXT`, `… cause_quote TEXT`. Nullable;
  `v2` rows stay `NULL`; append-only triggers are untouched. New subject fields live in the `subjects` JSON.
- **Parsing by version:** `extract.stored(entry, schema_version)` reads `v2` and `v3`. Today it reads only the current schema,
  so without this `enrich-replay` would skip every stored `v2` answer.
- **Counting `counted: false`:** `impacts.py` does not read this flag today. It must before `v3` can store an unlisted
  commodity, or unlisted names would be counted.
- A new version takes no old article by itself; only `--ids` does, and then the newest enrichment is the current one.
- **Rollback:** revert the code, keep step 25. `v3` rows stay; `v2` code does not parse `v3` answers and its replay skips them.

## 8. Evaluation

### 8.1 Data

| Set | Articles | Use |
|---|---|---|
| synthetic | the file beside this one | tests with a fake model; 0 calls |
| dev | the 5 articles of Run #2434 | smoke test and comparison with the stored `v2` answers. **Never scored**: the rules were shaped on them |
| test | 10, then 20 more (30) | the decision. Mixed: driver, price only, company, forecast, bulletin, several commodities, an unlisted name |

The labels file stays in the data folder, never in git. Test articles are labelled **before** their answers are read.

### 8.2 Metrics and gates

A *counted signal* is one (entity, metric, direction) of a claim that is counted. Counts are reported with every percentage.
10 articles can only **fail** `v3`; passing needs 30.

| Gate (all must hold) | Definition | Pass |
|---|---|---|
| counted precision | right counted signals / counted signals | ≥ 90 % |
| false confirmed | counted as confirmed, labelled forecast, allegation, plan or inference / counted | ≤ 3 % |
| opposite direction | counted with the reverse direction / counted | ≤ 3 % |
| undetected wrong entity | wrong entity with `evidence` / entities with `evidence` | ≤ 5 % |
| forced class | unlisted asset given a listed name and counted | 0 |

| Also measured | Pass |
|---|---|
| claim recall · counted-signal recall | ≥ 75 % · ≥ 70 % |
| `effect` right · `price_only` precision and recall | ≥ 85 % · ≥ 90 % |
| false merges · missed links | ≤ 2 % · ≤ 20 % |

Acceptance rate is shown and is **not** a criterion.

### 8.3 Subscription consumption

From `radar_executor_calls` (tokens per call are recorded already) plus one manual reading of the Codex usage page before and
after each stage.

| Metric | Pass (proposed; owner sets the last) |
|---|---|
| output + reasoning tokens per article, `v3` / `v2`, on the dev set | ≤ 1.25 |
| linking calls per run | ≤ 1 |
| wasted calls (failed, unusable, retried) / all | ≤ 10 % |
| input + output tokens per right counted signal | reported, compared between stages |
| projected use per allowance period at my daily volume | within the share I allow Radar (proposal: ≤ 25 %) |

### 8.4 Keeping or removing the frozen rules

One stored answer is scored twice offline, with the vetoes and wording downgrades on and off; **no extra call**. A rule stays if
it removes more wrong counted signals than right ones on the test set; otherwise it is removed from the `v3` path.

### 8.5 Call budget

Nothing is called in this phase. When I approve a stage, each has a hard `--max-calls` and ends with a usage reading; the
next one starts only on my word.

| Stage | Articles | `--max-calls` | `v2` baseline |
|---|---|---|---|
| 0 | synthetic | 0 | — |
| 1 | 5 dev | 4 | stored answers, free |
| 2 | 10 test | 6 | not run |
| 3 | 20 more test | 12 | not run |

`v3` is judged against the gates, not against a fresh `v2` run; that halves the use. The caps are ceilings: what they leave
over waits. Stages 1–3 need article texts from the Air, on a **copy** of the database in its own data folder, so that
production history is not mixed; that step needs its own approval.

## 9. Implementation plan (next phase, mocks only)

| # | Change | Files |
|---|---|---|
| 1 | `v3` schema and prompt; `v2` kept readable; version dispatch | `extract.py`, `replay.py` |
| 2 | step 25; mention checks, vetoes, unlisted keys | `migrations.py`, new `mention.py`, `entities.py`, `enrich.py` |
| 3 | classes and `counted: false` | `impacts.py`, `report.py` |
| 4 | development grouping, broad retrieval, one batched question | `events.py` |
| 5 | scoring: gates, judgments, vetoes on/off, consumption | `evaluate.py` |
| 6 | docs, glossary rows | `docs/` |

One pull request for 1–3, one for 4, one for 5, so each can be reviewed. Tests come from the synthetic file, plus: `v2` answers
replay unchanged; a `v2` claim counts exactly as today; a schema that the CLI cannot take fails in `codex-check`, not in a run.
No step needs a model call, a setting change or the Air.

## 10. Risks left open

- A mention that exists is not proof it is the **right** one. A wrong name from the same paragraph passes steps 1–2; only the
  vetoes (listed assets) and the labels catch it.
- `reading` and `attribution` are the model's own word.
- `development` can merge two things of one post; false merges are measured.
- A model or CLI upgrade can change behaviour with no code change: the test set is the regression, and rerunning it costs
  allowance.
- Strict-schema acceptance of the new fields by Codex 0.165.0 is not verified (no call was made).
