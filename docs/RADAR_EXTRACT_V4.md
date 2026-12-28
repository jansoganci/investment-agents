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
| support in another paragraph was lost | context had to be in the passage's paragraph | document-wide linking, section 4 |

## 2. The contract

New per claim, and `movement` **replaces** `change`:

| Field | Values | Who uses it |
|---|---|---|
| `measure` | the exact thing that changes, in English | me, and the "same event?" question |
| `movement` | `rises` `falls` `unchanged` `continues` `resumes` `stops` `mixed` `unknown` | code derives `change` |
| `product` | the measure is of a grade, input or derivative, not of the asset as a whole; else null | counting |
| `product_relation` | `subtype` `input` `derivative`, else null | shown; all three count the same |
| `market` | the country or area the measure is about, else null | keeping rows apart |
| `compared_to` | `previous_day` `previous_week` `previous_month` `previous_quarter` `year_earlier` `previous_period` (length unsaid) `year_to_date` `forecast` `plan` `other`, else null | keeping rows apart |
| `compared_words` | the words that say the comparison, copied from the passage, its paragraph or the title; else null | proving the length; not stored in its own column |

New per subject: `affects` = `own` (its own measure changes) · `exposed` (only through a mechanism) · `context` (only named) ·
`unclear` (the model abstains). `refers_by` = the words of the passage that point back to the subject, or null.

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
| `product` on a commodity | status `narrow`, whatever it would have been: no count, **no forecast column, no inference** |
| subject `exposed` | no reported movement; a driver gives it a `hypothesis`, never a count |
| subject `context` or `unclear` | nothing; `unclear` is kept and never put to me |
| a bank, agency or newspaper (`source_class: secondary`) listed as the subject | its role becomes `source_analyst` |
| a company name is a known company plus the claim's `anchor` | `company_includes_facility`, not counted, put to me when significant |
| the capitalised words after a company are the claim's `anchor` | they do not make a longer company |

**Subtypes.** A development is stored at its most specific level: the claim keeps `product` under its parent commodity, so it
is found there, and nothing of it is carried or weighted into the parent's signals. Code never joins claims of different
products, markets or comparisons into one event by itself. In the digest such a claim is named with its product, does not get
the score of a whole-commodity driver, and says it is not carried to the commodity. Price moves and pressure lines in the
digest are named and grouped by market and comparison period too. A **regional market** is not a subtype:
it is the same commodity, counted, and kept apart from a market that points the other way.

**Scope** (`impacts.py`, rules version 4). Claims of one row that differ in product, market or comparison **and point
different ways** stay in separate rows, each named by its scope; `price_signals` lists them as `commodity:aluminium @ china`.
When they agree, there is one row as before. `mixed` now means: the same market and measure pushed both ways, or the post
says mixed. Price columns are still never added together.

**Events.** Two developments are also compared when both have a policy cause (`regulation_trade`, `quota`, `capacity`) and
share a country or a sector, theme or chain. This only adds a candidate: the model still decides, `different` is the answer
when unsure, and there is still at most one batched question a run. Stored events are not regrouped.

## 4. Linking a claim to a name written elsewhere

No distance limit. The model proposes the link; code checks the words, the identity and the competition. Four ways are told
apart:

| Way | Stored as | Code asks |
|---|---|---|
| explicit mention | `reference: explicit` | the mention is in the passage |
| coreference ("the metal", "the company") | `reference: coreference` | `refers_by` is in the passage; the name is in an earlier sentence or the title; **no other candidate from there to the passage** |
| implicit subject (nothing points) | `reference: implicit` | the name is in the same paragraph, earlier, or in the title; **no other candidate anywhere in the post** (within one paragraph: in that paragraph) |
| economic inference | `affects: exposed`, or `reading: inferred` | never counted |

- **Candidate** = another name of the same kind that code knows: the name tables, my tags, and for companies also those the
  Eye and the answer named in this post. One that is only the reporting source competes with nobody.
- **Type**: a single word that points back cannot name a listed commodity or region when the subject is something else
  (`reference_type`).
- **Refused** (`reference_competing`, `mention_not_local`): another candidate; a name written only **after** the passage; a
  different item of a bulletin. The model's own `unclear` is the other way to abstain.
- A refused link keeps the subject and its reason. It counts nowhere and is **not** put to me: the review list still holds
  only an ambiguous identity that would change a counted signal.
- A topic shift that names no other candidate cannot be seen by code; that is the model's `unclear`.

This replaces, for `v4` answers, the same-paragraph rule of [v3, section 3](RADAR_EXTRACT_V3.md), and a title can now support
a claim.

## 5. Compatibility, export and Decision Desk

- Stored `extract.v2` and `v3` answers are read with their own schemas and judged as before.
- Nothing is asked again by itself. An article answered under v3 is taken up only when named (`--ids`); a named article that
  was still waiting under v3 must be named again.
- Local database step 27 only adds six nullable columns; `affects` and `reference` live in `subjects`. Writing needs step 27.
- `radar.v2` is unchanged: same fields and lists, no Worker or D1 change. A `narrow` signal is not sent. An `exposed`
  subject's signal is in the `hypothesis` family. An `unclear` one is not sent.
- **Scope travels in the claim's `flags`** (an open list of codes): `scope_subtype` / `scope_input` / `scope_derivative`,
  `scope_market_<region>` (`scope_market_other` for a market not in the region table: no free text leaves), `scope_vs_<…>`.
- One entity can have two rows in one family (two markets or periods); their claims' flags say which is which.
- **Comparison lengths.** A day, week, month, quarter or year is kept only when `compared_words` are whole words of the
  passage, its paragraph or the title. Otherwise the claim is `previous_period`: the length is unknown. Code has no list of
  period words. An unknown length is compared with nothing: its two directions are two rows and two digest lines, never
  "both ways", and no hypothesis is drawn where one label points both ways. The digest never folds two price moves with
  different figures into one.
- Decision Desk computes "opposing forces" and "contradiction" from claims, so it must read these flags. Until it does, it
  can call two markets opposing forces, and it shows each new code as a plain "check warning". The change is a separate pull
  request there; the sync is off, so nothing live is affected meanwhile.

## 6. Consumption (estimate, not measured)

The prompt is about 3,400 characters and the schema 620 longer than `v3`: about 1,000 input tokens a call, about 200 an
article in batches of five. The answer adds about 40 tokens a claim and 10 a subject: about 150 an article. Together roughly
**+300–400 tokens an article** on the measured ~2,031 (15–20%). Reasoning tokens could move either way. The gate stays:
output and reasoning at most 1.25 × the previous version on the dev articles.

## 7. A second review call: not built

What code still cannot check is whether `affects: own` and `effect` are true to the passage. A second, selective call could
ask only about claims that would be counted: "does this passage say that X's measure changed this way?"

- Benefit: it would catch unsupported causation and an `exposed` asset answered as `own`, the two failures that end in a
  wrong confirmed signal. How many of those remain is unknown until measured.
- Cost: about 150–250 tokens a checked claim, one batched call a run: about +400–700 tokens an article (+20–35%).

Recommendation: measure v4 first. Consider it only if `counted_precision`, `false_confirmed` or `wrong_scope` fail on unseen
articles.

## 8. Evaluation on unseen articles

The 15 articles of the two runs shaped this version: they are `dev` and are never scored.

1. Take **at least 30 articles neither run used**, chosen before any answer is read and not by what the model might get
   right. Include: policies reported twice, continuing or resumed flows, product grades, several markets in one post, general
   economic news, companies with mines, price-only posts and at least two bulletins.
2. Label blind ([LABELING.md](radar_eval/LABELING.md)), run, then judge every counted signal and entity. `wrong_scope` is a
   new verdict: right asset and direction, wrong product, market or period.
   Note for every counted entity how it was linked (`reference`): precision of `coreference` and `implicit` is read apart
   from `explicit`, and so is what was refused as `reference_competing`.
3. Gates are those of [v3, section 8](RADAR_EXTRACT_V3.md#8-evaluation), unchanged. `wrong_scope` is shown; such a signal is
   not `right`, so it lowers `counted_precision`.
4. Also read, by hand, what is **not** counted: claims with `exposed`, `unclear`, `narrow` or a refused link. Too much there means the rules take real
   signals away (watch `counted_signal_recall`).
5. Report tokens from `enrich-report` beside the scores.

Synthetic tests (`tests/radar/test_v4.py`) show what code does with an answer. They say nothing about accuracy.

## 9. Known limits

- `affects`, `movement`, `product`, `market` and the link are the model's judgment. A wrong answer passes every code check.
- Code sees only the candidates it knows: a company that is in no tag, not found by the Eye and not named in the answer
  competes with nothing.
- The implicit rule is strict on purpose: in a post about several metals a claim that names none of them is not counted.
- `refers_by` is checked for being in the passage, not for really pointing back.
- A clause-level quote helps the frozen wording rules; a whole sentence with a future clause can still downgrade a fact.
- A subtype signal is lost to the parent's columns even when it does say something about the asset.
- `market` is compared as written (after the region table): "Europe" and "European Union" are two markets.
- `period_text` is kept but not used to separate rows; only `compared_to` is. The length of the period measured (an August
  figure and a second-quarter figure, both against a year earlier) is not told apart.
- Code checks that `compared_words` are there, not that they say that length.
- A claim with no comparison at all (`compared_to` null) is compared with other such claims, as before.
- The digest shows the first few price moves and pressure lines only; with lengths kept apart there are more of them.
