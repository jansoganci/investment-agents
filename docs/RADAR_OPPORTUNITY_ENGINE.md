# Weekly Investment Intelligence Engine: design and prototype

2026-12-28 · **Experimental. Not approved, not scheduled, not production.**

| What | State |
|---|---|
| This design | proposed |
| Prototype `research_prototypes/opportunities/` | built and tested on synthetic data only |
| Real AI calls, real news, real prices, database, Drive, Hermes, Cloudflare | none |
| Agent 2, Agent 3, settings, migrations, shared contracts | unchanged |
| Portfolio information, trading, recommendations | none |

It extends section 4 ("Weekly Research (2B)") of [DAILY_RADAR_PLAN.md](DAILY_RADAR_PLAN.md).

## Goal

Find developments (supply, demand, commodity prices, regulation, technology) that may change a company's revenue, margins or
cash flow before the full effect is widely understood, and say what would prove that wrong.

**What this can and cannot do.** The engine structures research. It does not know what the market knows. Today's only input is
the Eye's newsletter posts, run weekly, so a speed advantage is not to be expected. Any advantage would come from following the
transmission to less obvious companies and from checking the thesis honestly. That is a hypothesis; section 7 measures it.

## Flow

```text
evidence (dated, sourced, typed)
  -> View(as_of): only what was published by that day                 world.py
  -> six questions, no score                                          significance.py
  -> transmission paths, at most 2 links (3 if documented)            transmission.py
  -> exposure: what is known, what is missing, scenario arithmetic    exposure.py
  -> instruments and what Agent 3 can analyse                         vehicles.py
  -> challenge: alternatives, counter-evidence, break conditions      challenge.py
  -> research now (<= 5) / watch / archive, with reasons              selection.py
  -> frozen snapshot -> outcomes after 3, 6, 12, 24 months            pipeline.py, evaluation.py
```

One rule from the Radar holds throughout: **code computes and decides, a model may only point at evidence.** The prototype has
no model at all.

## Input and the Radar

An evidence item uses the Radar's vocabulary: `attribution`, `state`, `effect`, `source_class`, giving a status of
`confirmed`, `planned`, `forecast`, `allegation`, `capacity`, `hypothesis` or `unconfirmed`. A later adapter can build evidence
from `radar_claims` and a development from `radar_events`; it is **not built**.

`world.py` copies two small rules from `shared/radar/impacts.py` (status and price pressure), because importing that module
loads the AI clients. A test compares them. The only production import is `shared.sectors` (Agent 3's out-of-scope table).

### PR #84 (`extract.v3`), read only

Reviewed while open; merged into `main` on 2026-12-28. Nothing in it was changed here.

Compatible: the prototype's status rule gives the same result as `extract.v3`'s on every combination of the fields involved (a
test compares all 576; the prototype tests pass on the merged tree). It already follows the PR's two permanent
decisions: pressures are never combined into one direction, and nothing is merged on closeness.

What the engine needs and `extract.v3` does not give:

| Need | Gap | Proposed answer |
|---|---|---|
| Materiality | `value_text` and `unit` are the words of one post; there is no market size | a small reference table of market sizes, each with source and year |
| "What was expected" | no baseline field | baselines recorded from primary outlooks before events; otherwise `unknown` |
| Official future policy | a decided, not yet effective quota is `planned`, so it is never counted | keep the counting rule; let research (not counting) accept a primary `planned` decision — **owner decision** |
| Duration | no field | only from a sourced figure; a forecast stays labelled a forecast |
| Company exposure | out of its scope | section 3 |

## 1. Significance and novelty

Six answers, each with its data and evidence ids. `unknown` is an answer; there are no weights and no defaults for data.

| Question | Answers | Rule |
|---|---|---|
| What changed? | yes · announced · forecast_only · no | a happened fact; else a primary-source decision; else a forecast; rumours change nothing |
| Material? | yes · no · unknown | affected volume / market volume, same unit, both sourced |
| Temporary or structural? | temporary · structural · unknown | only from a sourced duration (structural from 24 months) |
| What was expected? | expected · not_expected · unknown | only a baseline published before the change |
| Already priced in? | little · some · large move · unknown | asset and documented beneficiaries against a benchmark since the first report. Every series needs a close within 35 days of both ends; else `unknown`, unless a large move is already visible. A move is not proof of pricing-in |
| Testable? | yes · no | at least one break condition with metric, limit and date |

**A missing price is never "no movement".** A theme with no traded asset of its own (AI demand in the data) is therefore
`unknown`. `unknown` does not block research; it is labelled, and it ranks behind a little or partial move.

Novelty: `new`, `updated` (something happened or was decided since last week) or `repeat`. Another forecast or rumour does not
make a development new.

## 2. Transmission

An explicit graph. Relations: `produces`, `competes`, `consumes`, `supplies`, `substitutes`, `drives_demand`, `member`. A sign
travels along the path, so producers, users, suppliers, rivals and substitutes come out as possible winners or losers.

- Two links may be undocumented (shown as an assumption). A third link needs every link documented. Never a fourth.
- After a substitute only its producers are followed.
- A company hit by the event itself (the closed mine) is `mixed`: it loses volume while the price helps.
- Cut paths are counted and shown.
- At least one documented path is required for `research_now`.

The graph is hand-written here. In production it must be versioned with the date each link was added.

## 3. Financial exposure

A figure needs a source, period, scope and publication date. Missing figures are listed by name.

| Role | Evidence needed |
|---|---|
| producer, competitor | revenue share, production, operating margin, unit cost, hedged share, capex |
| consumer | input share of cost, cost of goods / revenue, hedged share, pass-through, inventory months |
| supplier | segment revenue share, order backlog, capacity use, capex |

Arithmetic only on a **scenario** of ±10% in the price, never a forecast:

- producer: revenue change = revenue share × 10% × (1 − hedged); margin with costs held still;
- consumer: gross margin change = input share × cost / revenue × 10% × (1 − hedged) × (1 − pass-through).

Missing hedge or pass-through gives a figure labelled "before hedging" or "before pass-through". Inventory months are shown as a
delay. Different periods or scopes are not combined. No estimate for a mixed direction or for demand suppliers.

**Where real figures would come from (not built).** SEC `companyfacts`, which Agent 3 reads, holds company-wide facts; revenue
by product or commodity, hedging and pass-through are in the filing's segment notes and text. That needs an extraction step with
a word-for-word quote check (`shared/sec/filing.quote_in`) and its own auditor card. This is the largest piece of real work.

## 4. Instruments

| Type | Exposure | Agent 3 today | Still to research |
|---|---|---|---|
| US-listed, SEC annual report (10-K, 20-F, 40-F) | equity | supported, unless bank, insurer, REIT or utility | filings, exposure, valuation |
| Non-US listing | equity | **unsupported** | local filings, accounting, currency, access |
| Equity ETF | basket | **unsupported** | holdings, concentration, fee, liquidity |
| Physical commodity ETF | direct, minus fees | **unsupported** | custody, fee, premium |
| Futures ETF, future | futures, not spot | **unsupported** | roll cost, curve, liquidity |
| Spot | reference only | **unsupported** | grade and location |

Unsupported candidates stay on the list, marked. A consequence worth knowing: electricity beneficiaries of AI demand are
utilities, which Agent 3 leaves out. The handoff to Agent 3 (later) goes through stored records, started by the owner.

## 5. Weekly selection

**Archive** if any: nothing happened or was decided · not material · a break condition is met · nothing new for 60 days.

Otherwise **watch** if any: forecast only · materiality unknown · not testable · no company · no documented path · a large price
move already · researched before and nothing new since · over the cap.

Otherwise **research now**, at most 5, **no minimum**. Over the cap, the order is fixed: happened before announced; long
duration (not on a forecast's word) before short; less moved before more moved; larger share; newer. The overflow gets its turn
later. A review date does not slide while nothing new arrives.

All limits are in [rules.json](../research_prototypes/opportunities/rules.json). **They are proposals, not calibrated.**

## 6. Independent challenge

Deterministic, run on every development:

1. Alternative explanations by pressure type (general rally, other supply, weaker demand, double ordering, new capacity, buyers'
   cuts, stock relocation). Code checks only the general rally, against a commodity basket; the rest are `unchecked` and become
   research tasks.
2. Counter-evidence listed; a confirmed item weakens the thesis.
3. Missing evidence: unanswered questions and missing company figures.
4. Break conditions, written before the outcome. `expired` (did not happen) needs an observation close to the deadline;
   otherwise `no_data`. Silence is not proof.
5. Review date: 30 days or the next deadline.

Verdict: `broken` · `weakened` · `untested` (materiality or the core exposure figure is missing) · `standing` (with the number
of unchecked alternatives shown).

**Later, not built.** An independent reader: a second model that gets only the claims and their quotes, not the writer's
reasoning, and answers pass / fail / not_found per claim, like the auditor cards. It may add doubts, never remove one raised by
code. It needs its own rule card, error test set, budget and approval.

## 7. Historical evaluation

- **Frozen decisions.** Each week writes a snapshot with a hash; an edited one is refused. Decisions are never recomputed.
- **No look-ahead.** The pipeline reads only through `View(as_of)`. Entry is the first close after the decision day.
- **Horizons** 3, 6, 12, 24 months; an unreached one is `not_matured`.
- **Three tracks, apart:** price (return, against benchmark, drawdown, plus the commodity), thesis (held, broken, still open,
  unknown), reported margin (change in percentage points).
- **Fresh prices at both ends.** The benchmark needs its own close within 35 days of the entry day and of the exit day, else
  there is no excess return.
- **Outcome of a direction:** `matched`, `missed`, `neutral` (no excess return; `eval_neutral_band` is 0, proposed),
  `not_directional` (mixed), `not_matured`, or `incomplete` (`series_stopped`, `no_entry_price`, `no_benchmark`). Only `matched`
  and `missed` enter a rate; the others are counted beside it.
- **Stopped series are kept but not judged.** The last price stays on the row. A delisting and a data gap look the same and
  must be checked by hand. **This can flatter the rate:** a company that failed leaves it, so read a rate only together with
  the incomplete counts.
- **Control group.** Watched and archived developments are measured too, so wrong exclusions show up.
- **Events weigh the same.** The rate is the mean of each event's own matched / (matched + missed), so an event with many
  companies does not dominate.
- **Small samples.** No rate under 20 judged events; at 5 a week and long horizons this takes many months.

**Replaying the past is weaker than it looks.** A graph, a thesis or a break condition written today carries hindsight, and a
model trained after a date already knows what happened. Only forward records, written at the time, are clean evidence. Historical
replays are useful for testing the code, not for claiming skill. Other limits of the prototype: developments and instruments
carry no creation date of their own, prices have no dividends or splits, and there is no currency conversion.

## 8. Prototype

```bash
uv run python -m research_prototypes.opportunities week --as-of 2030-03-10
```

```bash
uv run python -m research_prototypes.opportunities report --as-of 2030-03-10 --id copper-mine-halt
```

```bash
uv run python -m research_prototypes.opportunities samples
```

```bash
uv run pytest tests/research_prototypes -q
```

`week` also takes `--previous SNAPSHOT --out DIR`; `evaluate --snapshot FILE --eval-date 2032-06-30` measures a snapshot.
Nothing is written without `--out` (except `samples`, which rewrites the committed samples).

All companies ("Kurgu …"), symbols (`SYN.…`), figures, prices and events are invented and dated 2030, so they cannot be read as
news. Countries and places named in the brief appear only as the setting of a scenario.

Sample reports (Turkish): [week](../research_prototypes/opportunities/samples/00_hafta.md) ·
[copper](../research_prototypes/opportunities/samples/01_bakir.md) ·
[AI infrastructure](../research_prototypes/opportunities/samples/02_yapay_zeka_altyapisi.md) ·
[aluminium and beverages](../research_prototypes/opportunities/samples/03_aluminyum_icecek.md).

| Scenario in the data | Result on 2030-03-10 | Shows |
|---|---|---|
| Copper mine halt | research now, weakened | unaffected producers, hit producer, cable users, counter-evidence |
| AI infrastructure | research now | several chains, a utility and a non-US name unsupported |
| Aluminium cost, beverages | research now | hedging and pass-through shrink the headline effect |
| Rare-earth licences | research now, untested | no exposure figures |
| China steel exports | research now | a rival's margin pressure |
| LNG outage | watch | the cap of five |
| Nickel quota (Indonesia scenario) | watch | announced, price already moved |
| Refinery crack spread | watch | price already moved |
| Wheat drought | watch | forecast only |
| Zinc rumour · small tin halt · old lithium news | archive | rumour · immaterial · stale |

## Before any production use

Each step needs its own approval.

1. Owner decisions below.
2. Real reference data: market sizes, baselines, and prices for aluminium, nickel, lithium, rare earths, steel, LNG and crack
   spreads (none is in `settings.yaml` `commodity_symbols` today).
3. A read-only adapter from Radar events (after real-article extraction with `extract.v3`), writing a weekly file only. No AI.
4. Exposure extraction for a few companies, with quote check and audit.
5. A forward ledger (append-only tables) and the first 3-month review, before anyone relies on a result.

## Open decisions for the owner

| # | Question | Recommendation |
|---|---|---|
| 1 | May an announced, not yet effective, primary-source decision be researched? | yes, labelled |
| 2 | Are the limits (1% share, 24 months, 5% / 15% move, 60 days) right? | start with them, revisit after 3 months |
| 3 | Should a large price move push to watch? | yes for now; measure it with the control group |
| 4 | Should a tiny company-level effect (hedged, passed through) demote a development? | not yet; show it |
| 5 | Analyse utilities, ETFs or non-US names later? | no change until the forward ledger shows such candidates matter |
