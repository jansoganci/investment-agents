# Daily Radar E1a — `extract.v3` technical design

**State: implemented with mocked answers, 2026-12-28 (`DECISIONS.md`). Not merged, not on the Air, no real model call yet;
`radar.enrich` stays off.** The rest of the pipeline is in [RADAR_ENRICHMENT.md](RADAR_ENRICHMENT.md). Labeling: [radar_eval/LABELING.md](radar_eval/LABELING.md) ·
synthetic examples: [radar_eval/synthetic_examples.json](radar_eval/synthetic_examples.json).

**Idea.** `v2` asks the model for an English name and code looks for it again in Turkish text, so code grew linguistic rules.
`v3` asks the model to **point at the words it read**; code checks that those words are there, and where.

```text
model: claim · quote · original mention · canonical English name · context sentence · development id
code:  schema · quote and mention exist · where · numbers, dates, advice · vetoes · direction table · counting · audit
me:    the review list (ambiguous and significant names only) · labels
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

**Companies.** The mention and the canonical name must be the same words (legal words and endings aside) or be joined by a
confirmed tag; else `mention_unverified`, not counted. A confirmed tag is used only for exactly its own name: a name that is
merely close ("X Nickel" and "X") is `company_ambiguous`, keeps its own key and is not counted until decided. The key still
comes from tags and SEC's list; the model is never asked for a ticker. (Stricter than the first design, which allowed close
names: a subsidiary must never become its parent.)

**A shortened name** (`company_longer_name`). The model can return "Glencore" for "Glencore Nickel" in both fields, so code
also reads the words after the name: capitalised words that follow it make it a longer name, which keeps its own key, is not
counted and goes to the review list as `Glencore Nickel = Glencore` when significant. An ending closes a name ("Glencore'un
…"), legal words are not a longer name, and a listed place saying where is skipped ("Glencore Şili'deki …"). A post that
writes the longer name once holds its short form too. This errs towards holding: a site name after a company ("Glencore
Mutanda madeni") is held as well. Not seen: a word **before** the name, a lower-case continuation, a headline In Title Case.

**Unchanged, deterministic:** quote exists and its length, `value_not_in_quote`, numbers and units, `happened_on` window,
advice, claim count, `effect_change_mismatch` (two fields of the answer, no language involved), the direction table, combining
and confidence.

## 4. Unknown and ambiguous names

`canonical` is free text in the schema, on purpose: a closed `enum` would force the model to choose a wrong one. **Code**
decides what a name is. The policy is permanent (`DECISIONS.md`).

| Case | Key | Counted | Put to me |
|---|---|---|---|
| listed (the table's canonical and English synonyms) or a confirmed tag's `maps_to` | `commodity:<name>` | yes, with evidence | no |
| unknown (`ferrochrome`) | `commodity:unlisted:<slug>`, same for region and sector | no | never: it waits |
| unknown but sharing a word with a listed one (`copper concentrate`) | as above | no | if significant |
| company with no tag, unlike any tag | `company:name:<slug>` | yes, with evidence | no |
| company close to a tagged one, or written words that are not the name given | own key | no | if significant |

**Significant** = settling the name would add a counted signal (a fact that happened, stated, about a direct subject, with a
driver or a movement). An unlisted or ambiguous name never brings claims together in an event.

**The review list** is one consolidated list, never a notification: `enrich-report --review` (add `--all` to see the names that
only wait); `enrich-report --days N` includes it. Nothing is scheduled.

**Decisions** are rows of `radar_mappings`, append-only, and are applied when claims are read, so the history stays and a
decision can be corrected. They apply to every stored claim with that name; events already made are not re-clustered.
`enrich-eval` compares a subject by its key, so a correction also changes the next evaluation; a verdict I gave on the old
identity is not carried over (the signal asks to be judged again).

```bash
uv run python -m shared.radar enrich-map --kind commodity --name "copper concentrate" --same commodity:copper
```

`--new` = it is a thing of its own, count it. `--ignore` = never count it. `--reset` = take my decision back. For written
words that are not the given name, the name is the pair shown in the list (`"words = canonical"`), so deciding about a
subsidiary never decides about its parent. A confirmed tag still works as before for answers stored or replayed later.

Suffix forms make every "mention → name" pair new, so **no approval per pair** is asked: listed commodities count by default
once the checks and vetoes pass.

## 5. Claim classes and price columns

| Class | Rule (first that fits, per subject) | Counted |
|---|---|---|
| `unsupported` | no evidence, or a veto | no |
| `unlisted` / `unverified` | an unknown name / a company not settled | no |
| `hypothesis` | `reading: inferred`, and every producer/user group row made by code | no |
| `allegation` | `attribution: allegation` | no |
| `forecast` | `attribution` or `state` is `forecast` | no |
| `capacity` | `metric: capacity` | no |
| `planned` | `state` planned or proposed | no |
| `confirmed` | `attribution: fact` and `state: happened` | yes |
| `unconfirmed` | anything else | no |

The frozen wording signals (`forecast_wording`, `allegation_wording`, `capacity_wording`, `change_word_mismatch`,
`change_negated`) stay on for `v3` as downgrades until section 8.4 says otherwise.

**Price columns (permanent decision).** A commodity's price signals are never combined into one direction:

| Column | From |
|---|---|
| `observed` | a price movement the post saw or reports, confirmed |
| `supply_pressure` | confirmed `supply_up` / `supply_down` drivers |
| `demand_pressure` | confirmed `demand_up` / `demand_down` drivers |
| `inventory_pressure` | confirmed `inventory_up` / `inventory_down` drivers |
| `forecast` | anything about the price that is a forecast |
| `hypothesis` | the model's own conclusions; group implications are separate `hypothesis` rows, one per column they come from |

A seen price movement (`kind: observation`) is new in `v3`: it fills `observed` only, gives no group implication and takes no
part in a `v2` claim.

## 6. Events

- **Within a post:** claims with the same `development` id join one event (`decided_by = model`). No extra call. A claim whose
  entity is unsupported does not bring events together.
- **Across posts:** code retrieves broadly — same listed commodity or company, or same anchor, within 14 days; family and
  country no longer filter; at most 5 candidates per development. Claims of one answer are never compared with each other: the
  model already called them different developments. Two equal numbers on the same anchor within 2 days still join by code.
- **One question per run** holds all new developments and their candidates (at most 20 in a question): the answer gives, per
  new development, a candidate or none and `same_report` / `development` / `related` / `different`. A development found earlier
  in the same run can be a candidate. An answer that does not fit joins nothing. Claims of `v2` answers keep the `v2` rules.
- `radar_event_claims` and its corrections stay as they are.

## 7. Storage and backward compatibility

- **Database step 25:** `radar_claims` gains `development`, `reading`, `cause_quote` (nullable; `v2` rows stay `NULL`;
  `reading` is what marks a `v3` claim); new table `radar_mappings`. New subject fields live in the `subjects` JSON.
- **Parsing by version:** `extract.stored(entry, schema_version)` reads `v2` and `v3`, each with its own schema.
- **`v2` claims** keep their checks, keys, classes and event rules, so `enrich-replay` compares like with like. Their company
  keys were made with close-name matching; those rows are not rewritten.
- **`counted: false`** is now honoured by the impact rules and by event linking.
- **Shown differently for every claim:** price pressure is no longer one number; each row says which driver it comes from.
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

`enrich-eval` scores one stored answer twice offline, with the vetoes and wording downgrades on and off; **no extra call**. It
lists the signals that only count without them, to be judged like the others. A rule stays if it removes more wrong counted
signals than right ones on the test set; otherwise it is removed from the `v3` path (a change I approve first).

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

## 9. Where it is

| What | Files |
|---|---|
| schema, prompt, `v2` readers | `extract.py` |
| mention checks and vetoes; names and keys | `mention.py`, `entities.py`, `checks.py`, `enrich.py` |
| my decisions and the review list | `mappings.py`, `migrations.py` (step 25) |
| classes, price columns | `impacts.py`, `report.py` |
| development grouping, the batched question | `events.py` |
| replay for both versions | `replay.py` |
| gates, judgments, rules on/off, consumption | `evaluate.py` |
| tests on the synthetic posts | `tests/radar/test_v3.py` |

No setting changed. Not verified: that Codex 0.165.0 and the subscription endpoint accept the `v3` schema and the linking
schema (both pass the strict-schema rules in a test; no call was made). The first stage-1 call will show it.

## 10. Risks left open

- A mention that exists is not proof it is the **right** one. A wrong name from the same paragraph passes steps 1–2; only the
  vetoes (listed assets) and the labels catch it.
- `reading` and `attribution` are the model's own word.
- `development` can merge two things of one post; false merges are measured.
- A model or CLI upgrade can change behaviour with no code change: the test set is the regression, and rerunning it costs
  allowance.
- Strict-schema acceptance of the new fields by Codex 0.165.0 is not verified (no call was made).
