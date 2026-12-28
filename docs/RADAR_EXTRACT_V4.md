# E1a — `extract.v4`: what changed, where, and whose measure it is

`extract.v4` keeps everything in [`extract.v3`](RADAR_EXTRACT_V3.md) (the model points, code verifies; name policy; claim
classes; separate price columns) and adds what was missing to read a change correctly. This page lists only the differences.

**Implemented and tested with made-up posts and mocked answers only. No model was asked. How well it reads real articles is
not measured.** All switches stay off.

## 1. Why

Two real runs (15 articles, owner's report) showed wrong readings that code could not catch: the answer had no place to say
them. A claim had one `effect` for every subject it listed, "up" or "down" and nothing else, and no product, market or period.

| Reported failure | Root cause | What answers it |
|---|---|---|
| general spending became gasoline demand | one effect applied to every subject; a mechanism looked like a statement | `measure`, `affects: exposed` |
| continued exports became more supply | only up and down could be said | `movement: continues` |
| billet stocks became aluminium stocks | no product | `product` |
| nickel cost support reached cobalt and sulphur | one effect applied to every subject | `affects`, one claim per change |
| markets, products and periods made false "mixed" | no market, product or period; rows combined across them | `market`, `product`, `compared_to`; scoped rows |
| a done change beside a plan became a forecast | state not tied to the one change; the whole sentence quoted | one change per claim, clause-level quote |
| "Glencore Koniambo" as one company | code read the capitalised mine name as a longer company name | the claim's `anchor` separates them |
| one policy became two events | candidates needed a shared commodity, company or anchor | a policy candidate path |
| a commodity missed behind an agency or a ship | the reporter or the vehicle taken as the subject | prompt rule; reporter role set by code |
| support in another paragraph was lost | context had to be in the passage's paragraph | a bounded earlier-paragraph rule |

## 2. The contract

New per claim, and `movement` **replaces** `change`:

| Field | Values | Who uses it |
|---|---|---|
| `measure` | the exact thing that changes, in English | me, and the "same event?" question |
| `movement` | `rises` `falls` `unchanged` `continues` `resumes` `stops` `mixed` `unknown` | code derives `change` |
| `product` | a narrower grade, form or stage than the asset, else null | counting |
| `market` | the country or area the measure is about, else null | keeping rows apart |
| `compared_to` | `previous_period` `year_earlier` `year_to_date` `forecast` `plan` `other`, else null | keeping rows apart |

New per subject: `affects` = `own` (its own measure changes) · `exposed` (only through a mechanism) · `context` (only named).

The stored `change` keeps its old words, so every reader of it works as before: rises and resumes → `up`; falls and stops →
`down`; unchanged and continues → `unchanged`.

## 3. What code does with it

The model judges meaning; code only applies what follows from the answers. No new word list or regular expression.

| Rule | Effect |
|---|---|
| `movement` is `unchanged` or `continues` and there is an `effect` | the effect is dropped (`effect_without_change`, flagged) |
| `effect` against the derived `change` | refused as before (`effect_change_mismatch`) |
| `movement` is `resumes` or `stops` | the rise/fall verb check does not apply |
| `product` is only the asset's own name | ignored |
| `product` on a commodity | status `narrow`: shown with its product, **not counted** for the asset |
| subject `exposed` | no reported movement; a driver gives it a `hypothesis`, never a count |
| subject `context` | nothing |
| a bank, agency or newspaper (`source_class: secondary`) listed as the subject | its role becomes `source_analyst` |
| a company name is a known company plus the claim's `anchor` | `company_includes_facility`, not counted, put to me when significant |
| the capitalised words after a company are the claim's `anchor` | they do not make a longer company |

**Scope** (`impacts.py`, rules version 4). Claims of one row that differ in product, market or comparison **and point
different ways** stay in separate rows, each named by its scope; `price_signals` lists them as `commodity:aluminium @ china`.
When they agree, there is one row as before. `mixed` now means: the same market and measure pushed both ways, or the post
says mixed. Price columns are still never added together.

**Evidence.** For a **commodity** only, never in a bulletin: the context sentence may be in an earlier paragraph
(`evidence: topic`) when no paragraph from there to the passage names another listed commodity. Companies, regions and
sectors keep the same-paragraph rule. A title-only mention is still not counted.

**Events.** Two developments are also compared when both have a policy cause (`regulation_trade`, `quota`, `capacity`) and
share a country or a sector, theme or chain. This only adds a candidate: the model still decides, `different` is the answer
when unsure, and there is still at most one batched question a run. Stored events are not regrouped.

## 4. Compatibility

- Stored `extract.v2` and `v3` answers are read with their own schemas. A v3 claim has no new field, so its status and rows
  are what they were.
- Nothing is asked again by itself. An article answered under v3 is taken up only when named (`--ids`); a named article that
  was still waiting under v3 must be named again.
- Local database step 27 only adds five nullable columns; `affects` lives in `subjects`. Writing needs step 27.
- `radar.v2` is unchanged: same fields and lists, no Worker or D1 change. A `narrow` signal is not exported. An `exposed`
  subject's signal is in the `hypothesis` family. One entity can now have two rows in one family (two scopes), and the
  record does not say which scope a row has.

## 5. Consumption (estimate, not measured)

The prompt is about 2,500 characters and the schema 430 longer: about 750 input tokens a call, about 150 an article in
batches of five. The answer adds about 30 tokens a claim and 4 a subject: about 100 an article. Together roughly **+200–300
tokens an article** on the measured ~2,031 (10–15%). Reasoning tokens could move either way. The gate stays: output and
reasoning at most 1.25 × the previous version on the dev articles.

## 6. A second review call: not built

What code still cannot check is whether `affects: own` and `effect` are true to the passage. A second, selective call could
ask only about claims that would be counted: "does this passage say that X's measure changed this way?"

- Benefit: it would catch unsupported causation and an `exposed` asset answered as `own`, the two failures that end in a
  wrong confirmed signal. How many of those remain is unknown until measured.
- Cost: about 150–250 tokens a checked claim, one batched call a run: about +400–700 tokens an article (+20–35%).

Recommendation: measure v4 first. Consider it only if `counted_precision`, `false_confirmed` or `wrong_scope` fail on unseen
articles.

## 7. Evaluation on unseen articles

The 15 articles of the two runs shaped this version: they are `dev` and are never scored.

1. Take **at least 30 articles neither run used**, chosen before any answer is read and not by what the model might get
   right. Include: policies reported twice, continuing or resumed flows, product grades, several markets in one post, general
   economic news, companies with mines, price-only posts and at least two bulletins.
2. Label blind ([LABELING.md](radar_eval/LABELING.md)), run, then judge every counted signal and entity. `wrong_scope` is a
   new verdict: right asset and direction, wrong product, market or period.
3. Gates are those of [v3, section 8](RADAR_EXTRACT_V3.md#8-evaluation), unchanged. `wrong_scope` is shown; such a signal is
   not `right`, so it lowers `counted_precision`.
4. Also read, by hand, what is **not** counted: claims with `exposed` or `narrow`. Too much there means the rules take real
   signals away (watch `counted_signal_recall`).
5. Report tokens from `enrich-report` beside the scores.

Synthetic tests (`tests/radar/test_v4.py`) show what code does with an answer. They say nothing about accuracy.

## 8. Known limits

- `affects`, `movement`, `product` and `market` are the model's judgment. A wrong answer passes every code check.
- A clause-level quote helps the frozen wording rules; a whole sentence with a future clause can still downgrade a fact.
- A subtype signal is lost to the price column even when it does say something about the asset.
- `market` is compared as written (after the region table): "Europe" and "European Union" are two markets.
- `period_text` is kept but not used to separate rows; only `compared_to` is.
- Regions and sectors named in another paragraph are still not counted.
