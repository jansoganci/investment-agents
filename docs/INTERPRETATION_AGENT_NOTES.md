# Agent 5 (Interpretation): notebook

2026-12-29 · **A notebook, not a design.** Only Agent 5's first job, answering a question from the news, is [written](INTERPRETATION_AGENT.md) (2026-12-30); nothing else here is built or approved.

[Decided](../DECISIONS.md) on 2026-12-29: Agent 1 (Eye) collects the posts, Radar (a layer without an agent number) structures
only what they say. What concludes or predicts belongs to a later Agent 5. This file keeps what the project already has and learnt about that work.

Every statement below is one of three kinds, and they are never mixed: **rules** (approved or proposed), **measurements**
(what a trial showed, with its limits) and **hypotheses** (not proven). The research scope near the end is different: it
holds ideas and questions, and claims nothing.

> **Changed on 2026-12-30:** Radar finds posts instead of taking them apart ([design](RADAR_SEARCH.md)). Agent 5 would read the original posts itself;
> where this page says "recorded by Radar", read "stated in a post Radar found". The line between fact and conclusion stays.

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

## Research scope to consider later

Added on 2026-12-29 at the owner's request. **Ideas only: no approval to build anything.** The questions are examples, not
findings. The data sources are possibilities: access, licence, cost and quality have **not** been checked.

Limits for the whole section:

- Eye keeps its present tasks. Radar stays a separate layer without an agent number. Research, Analysis and Portfolio do not change.
- Agent 5's analyses are never written back into the facts Radar recorded.
- The owner's portfolio is outside Agent 5: it neither reads nor uses it.
- The [rules](#rules) above apply here too. A named company needs its own figures, a causal chain stays short (rule 9), and
  every conclusion says what would prove it wrong.
- An outcome is a candidate or a question for research, never a buy or sell signal. The owner decides.

**The owner's own questions** (2026-12-30, examples; most need more than news):

- Why does platinum move apart from gold, silver and palladium? (prices as well)
- Which sectors and companies does a higher oil price help or hurt? A rate cut of 25 basis points? A closed Strait of Hormuz?
- Which subjects are in the news clearly more often than a month ago? (counting, not searching)
- Where does demand grow faster than supply, and where do stocks fall while the price has not moved yet?
- Which institutions changed their view, and whose forecasts came true? (needs a longer archive)

### 1. Economic effects

**Purpose:** work out what a recorded change may mean for prices, sectors and companies.

**Topics**
- Price pressure concluded from changes in supply, demand and inventory.
- Direct and indirect economic effects.
- Companies that may gain and companies that may lose.
- How an effect passes from one sector to another.

**Example questions**
- A large copper mine stops for three weeks. Is the lost volume big enough to matter, or do stocks cover it?
- Which producers are not hit by the stop, and which cable makers buy at the market price?
- Through which steps does a higher gas price reach fertiliser, and then food producers?

**Possible data:** Radar's records; production, consumption and stock statistics (USGS, EIA, commodity study groups);
exchange warehouse stocks; input-output tables (BEA, OECD); company annual reports.

### 2. Macroeconomics

**Purpose:** put a development into its interest-rate, inflation and currency setting.

**Topics**
- Relations between interest rates, inflation, currencies, bonds and commodities.
- Historical effects of central bank decisions.
- Differences between what was expected and what happened.
- Comparison of similar economic periods.

**Example questions**
- What did gold, the dollar and long bonds do in the 3, 6 and 12 months after earlier first rate cuts?
- Was the inflation figure a surprise, or only high?
- Which earlier period resembles today, on which measures, and where does the resemblance end?

**Possible data:** FRED; central bank statements and rate decisions; BLS, Eurostat and TCMB statistics; bond yields and
exchange rates; published surveys of expectations. Surprise needs the expectation as it stood **before** the release.

### 3. Economic dependencies of companies

**Purpose:** know which outside changes reach a company's costs, sales and margin, and how strongly.

**Topics**
- Exposure to raw materials, energy, currencies and regions.
- Relations with suppliers, customers and competitors.
- Effect of costs on gross profitability.
- Ability to pass prices on, and hedging.

**Example questions**
- What share of the cost of sales is aluminium, and does the company say so itself?
- After earlier cost increases, did gross margin recover, and after how many quarters?
- How much of next year's need is hedged, and until when?

**Possible data:** annual and quarterly reports (10-K, 10-Q, 20-F): risk factors, segments, market-risk and hedging notes, large
customers; earnings call transcripts; Agent 3's published figures, read only.

### 4. Themes and trends

**Purpose:** notice when an investment theme appears, broadens, weakens or moves to another bottleneck.

**Topics**
- Discovery of new investment themes.
- Themes gaining or losing strength, and how broad their base is.
- Breadth of a theme in the economy and on the stock market, kept apart.
- Bottlenecks that move from one place to another.
- Companies that may benefit indirectly and are not much discussed yet.

**Example questions**
- Is the theme spreading to more companies and orders, or only repeated about the same three names?
- Do sales and investment confirm it, or only share prices?
- Chips were the bottleneck. Is it now power, cooling or transformers?

**Possible data:** Radar's records and the Counter's counts over time; company investment and order figures; sector and theme
index members and prices; lead times and capacity statements in filings. Being mentioned often is attention, not strength.

### 5. Supply, demand and sector cycles

**Purpose:** see where a sector stands in its cycle and how much one event weighs in it.

**Topics**
- Capacity investment, supply deficits and surpluses.
- Inventory levels against their own history.
- Weight of a production cut in the global market.
- Analysis of sector cycles.
- Share of announced investments that is really carried out.

**Example questions**
- What share of world output does the closed mine produce?
- Are stocks low for this time of the year, or only lower than last month?
- Of the projects announced five years ago, how many opened, how late and at what size?

**Possible data:** USGS, EIA, IEA, USDA and commodity study groups; exchange stocks; company project announcements followed to
completion; long price and investment series. Announced, decided, being built and producing must stay apart.

### 6. Historical relations and correlation

**Purpose:** test whether a supposed relation existed, how strong and how stable it was.

**Topics**
- Relations between commodity prices and company financials.
- Delay until an economic development shows in the financial statements.
- Performance of assets after similar events in the past.
- Change of correlations over time.
- Correlation kept apart from causation.

**Example questions**
- With what delay did copper prices show in this producer's operating margin?
- Did the relation hold in every five-year period, or only in one?
- How many similar events are there? Three cases are examples, not evidence.

**Possible data:** quarterly financials from SEC filings with their filing dates; long daily or monthly prices; a dated list of
past events. Only what was published by a given day may be used for that day, and failed or delisted companies must be included.

### 7. Expectations and what is priced in

**Purpose:** compare what was expected, what was promised, what happened and what the price already did.

**Topics**
- Institutions' forecasts, their revisions and how often they came true.
- How often a company's management reached its own targets.
- Whether a development is already in the price.
- Operating performance and share price moving apart.

**Example questions**
- How far off were this bank's copper forecasts one year ahead, and always in the same direction?
- In how many of the last twelve quarters did management meet its own guidance?
- Profit grew for four quarters and the share fell. What else changed?

**Possible data:** forecasts, views and target prices recorded by Radar with their holder and date, once that is built; company
guidance in filings; prices against a benchmark; consensus estimates, which are usually paid. A price move is not proof that
something is priced in.

### 8. Discovery of investment opportunities

**Purpose:** hand over a short list of companies worth researching, each with its reason.

**Topics**
- Companies not researched enough yet.
- Second- and third-order economic beneficiaries.
- Mismatch between financial improvement and valuation.
- New research candidates, named with their reasons.

**Example questions**
- Who supplies the companies that everybody already talks about?
- Which company's margins improved for a year while its valuation stayed below its own history?
- Why might this candidate have been overlooked, and is there a good reason for it?

**Possible data:** the paths of topics 1 and 3; SEC company list and financials; valuation history; number of mentions in the
posts. A third-order link needs every step documented (rule 9). Zero candidates is a normal result.

### 9. Questioning the thesis

**Purpose:** look for what would prove an investment thesis wrong before trusting it.

**Topics**
- Developments that support the thesis and developments that contradict it.
- Alternative technologies and substitute products.
- Inconsistencies in management's statements.
- Risks nobody researched, and counter-arguments.

**Example questions**
- What is the strongest case against this thesis, and who makes it?
- At which price do customers switch from copper to aluminium?
- What did management say about the same subject a year ago, and what changed?

**Possible data:** Radar's records on both sides; successive filings and call transcripts of one company; competitors' filings;
patent and technology reports; the `challenge` part of the opportunity prototype.

### 10. Scenarios and sensitivity

**Purpose:** show what a result depends on, without presenting a scenario as a forecast.

**Topics**
- Optimistic, base and pessimistic scenarios.
- Effect of economic variables on revenue, cost and margin.
- Critical thresholds, assumptions and uncertainties.

**Example questions**
- If copper falls 20%, what happens to revenue, unit cost and margin, all else equal?
- Below which price does the project stop earning money?
- Which single assumption changes the result most, and how well is it known?

**Possible data:** sensitivity tables that companies publish; segment figures, unit costs and hedging notes in filings;
historical ranges of prices and currencies. Every assumption is written down with its source, and a missing one is named.

## Before it starts

- Radar has passed its own measurement. Wrong facts would make wrong conclusions that Agent 5 cannot repair.
- The [open decisions](RADAR_OPPORTUNITY_ENGINE.md#open-decisions-for-the-owner) of the opportunity engine are answered.
- The owner says so.

## Ideas, newest first

- 2026-12-29 · Owner: a first pass without thinking for all news; a second, selective pass with thinking for important or
  contradictory developments and for effects on companies and sectors.
