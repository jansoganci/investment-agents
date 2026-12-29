# Agent 5 (Interpretation): notebook

2026-12-29 · **A notebook, not a design. Agent 5 is not built, scheduled or approved as a feature.**

[Decided](../DECISIONS.md) on 2026-12-29: Agent 1 (Eye) collects the posts, Radar (a layer without an agent number) structures
only what they say. What concludes or predicts belongs to a later Agent 5. This file keeps what the project already has and learnt about that work.

Every statement below is one of three kinds, and they are never mixed: **rules** (approved or proposed), **measurements**
(what a trial showed, with its limits) and **hypotheses** (not proven).

## The line between the two

A piece of information belongs to Radar when the post **states it explicitly**. The proof may be one sentence, several
sentences or whole paragraphs of that post; all of them are quoted. A model's own conclusion is never accepted, however likely
it is, and joining passages may not add anything that none of them says.

| Radar, structured news | Agent 5, interpretation (later) |
|---|---|
| "Production at the mine is stopped until 15 January" (mine in one sentence, date in another) | "Copper supply falls, so its price may rise" |
| "The post says the price rose because of the strike" (a cause the post states) | "These two events are connected", said by no post |
| "The bank expects 3% less supply" (a forecast, with the bank as its holder) | "The bank is probably right" |
| "The broker's target price is 40 dollars" (a view, with the broker as its holder) | "The share is cheap" |
| "The company owns the mine", if the post says so | "Its rival may gain" |

## What moves here, and where it is today

Nothing has been moved or removed yet. Each change of code needs its own approval.

| Part | Today | Note |
|---|---|---|
| Price-pressure table | `PRESSURE` in `shared/radar/impacts.py` | rule 1 |
| "Producers gain, users lose" | `_hypotheses` in `impacts.py` | rule 2 |
| Good or bad for a company | `GOOD_FOR_COMPANY`, `BAD_FOR_COMPANY` in `impacts.py` | volume, selling price, margin, revenue up = good; input cost up = bad |
| `effect` | `shared/radar/extract.py` | an economic label given by the model |
| `affects: exposed` | `extract.py` | "touched only through a mechanism" is a conclusion |
| `reading: inferred` | `extract.py` | a conclusion of the model |
| Roles `supplier`, `customer`, `competitor` | `extract.py` | nothing counts them today |
| Chains (`copper_cable`, `nickel_stainless`, `lithium_batteries`) | `extract.py` | a map of the economy, not something a post says |
| Pressure arrows and conclusion lines | `shared/radar/digest/` | the digest would then list facts only |
| Pressure and hypothesis columns | `shared/radar/export_v2/`, Decision Desk | a shared contract: both repositories change together |
| Weekly opportunity engine | `research_prototypes/opportunities/`, [design](RADAR_OPPORTUNITY_ENGINE.md) | synthetic data only; a starting point |

`impacts.py` cannot simply be deleted: event grouping, the digest, the export and the evaluation also use its `status`, `scope`,
`market` and `own`, which describe facts and stay with the news.

## Rules

**Approved earlier** (`DECISIONS.md`, [enrichment](RADAR_ENRICHMENT.md)); they move here unchanged:

1. **Pressure.** Supply down, inventory down, demand up: upward. Supply up, inventory up, demand down: downward.
2. **Groups, never one company.** From one confirmed pressure: the producers' selling price and the users' input cost move
   with it. Always a hypothesis, low confidence, never counted.
3. **Pressures are never added up.** Supply, demand and inventory pressure, the seen price, forecasts and hypotheses stay in
   separate columns. No overall direction without the owner's explicit approval.
4. **A seen price move explains nothing by itself.** It gives no pressure and no hypothesis.
5. **A product is not its commodity.** A subtype, input or derivative never moves the parent's signals.
6. **A margin is never derived from an input's price alone.**
7. **Comparisons of different lengths, and different markets, are never mixed.**

**Proposed** in the opportunity engine's design or here; not approved for real use:

8. Unknown is an answer. Missing data never becomes "no", "neutral" or a default.
9. At most two causal links from an event to a conclusion; a third only when every link is documented.
10. A conclusion shows its reason, its evidence and what would prove it wrong.

## Measurements

Limits that hold for all of them: 30 posts of 8 to 28 December, most from the last week; labels written by an AI agent before the models were asked, not by the
owner; one run per model; old question (`extract.v4`), which asks for facts and conclusions together. Raw answers stay on the Air.

| 2026-12-28 | Codex (`gpt-6-sol`, medium) | DeepSeek Flash, thinking off |
|---|---|---|
| Posts with a usable answer | 30 of 30 | 25 of 30 |
| Expected developments found, same 25 posts | 76.5% | 82.4% |
| Expected signals found, same 25 posts | 50.0% | 36.5% (may be low: the trial's own repair can hide signals) |
| `effect` right, same 25 posts | 78.6% | 64.3% |
| Counted signals judged right | 48 of 58, all 30 posts | about 23 of 33, read from the quotations only |

The last row was judged in two different ways and is not a comparison of the two models.

Seen in the answers:

- 41 subjects in the six DeepSeek calls had the value `context`, which belongs to `affects`, in the field `role`.
- With thinking on, Flash used 59,198 of 64,000 tokens on thought for five posts and did not finish its answer. With thinking
  off, the same five posts took 26 seconds.
- Both models recorded metallurgical coke as coking coal.
- Single cases of a policy recorded as its result ("export tax" as "exports fell"), a level recorded as a change ("a quarter
  below its peak" as "mixed"), profit as revenue, a purchase price as a selling price, a premium as the price.

## Hypotheses, not proven

| # | Hypothesis | What would test it |
|---|---|---|
| H1 | Asking for facts and conclusions in one question makes both worse | facts-only question on the same 30 posts against the table above |
| H2 | The missing DeepSeek signals come mostly from interpretation fields, not from missed facts | the same run, error by error |
| H3 | One post per call is more accurate than five, or at least not worse | paired trial, one post against five |
| H4 | DeepSeek's strict mode (beta) ends most format errors | usable answers in that trial |
| H5 | A second pass with thinking, only for selected events, gives better conclusions than one pass | needs H1 first; then a blind comparison on past events |
| H6 | Following links to less obvious companies gives an advantage | the opportunity engine's forward ledger, after 3 to 24 months |

## How it could work (proposal, rests on H1 and H5)

1. Input: recorded events, not posts. Code picks the few that are important, contradictory or unclear.
2. Thinking on, with a hard token limit. The model is not chosen; measurement decides.
3. Output: a possible effect, its reason, its evidence (event ids), what is missing, what would prove it wrong.
4. Stored apart from the news and never written back into it. Marked as a conclusion. The owner decides.
5. First test on past events whose outcome is known, using only what was published by that day.

## Before it starts

- Radar has passed its own measurement. Wrong facts would make wrong conclusions that Agent 5 cannot repair.
- The [open decisions](RADAR_OPPORTUNITY_ENGINE.md#open-decisions-for-the-owner) of the opportunity engine are answered.
- The owner says so.

## Ideas, newest first

- 2026-12-29 · Owner: a first pass without thinking for all news; a second, selective pass with thinking for important or
  contradictory developments and for effects on companies and sectors.
