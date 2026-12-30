# Radar v5: the simplified record and how it is measured

**Parked on 2026-12-30:** Radar becomes a [searchable archive](RADAR_SEARCH.md). This page and the code are kept, not developed.

2026-12-29 · Schema [approved](../DECISIONS.md). **A prototype in `research_prototypes/radar_v5/`: nothing in the system imports
it, and the running system, `extract.v4` and all stored records are unchanged.** Two paid trials of the same 10 posts
were made, before and after the changes below: [results](RADAR_V5_TRIAL.md).

Radar is the layer between Eye and Research. It stores only what a post says. Effects on prices or companies, and how good a
forecast was, belong to Agent 5.

## The 20 fields

| Field | Holds |
|---|---|
| `event` | records of one development in a post share this number |
| `category` | the general subject: price, inventory, production, capacity, trade, demand, cost, policy, labour, incident, results, deal, macro, analyst_view, other |
| `metric` | exactly what is measured, from the [controlled list](../research_prototypes/radar_v5/metrics.py) |
| `what` | what the record is about, in a few words; for a view, the view |
| `movement` | rises, falls, unchanged, starts, stops, stays_stopped, resumes, continues |
| `status` | happened, planned, proposed, forecast, claimed, opinion, unclear |
| `commodities` | name, product (form), the post's word |
| `companies` | name, the post's word |
| `places`, `sector`, `facility`, `market` | only if the post names them |
| `start_date`, `end_date` | as exact as the post is |
| `compared` | what a change is measured against |
| `numbers` | value, unit, currency, qualifier (exact, about, greater_than, less_than, at_least, at_most), meaning (level, change, total, limit, previous, probability, other), period or horizon |
| `stated_cause` | the cause the post itself gives |
| `source` | whose information, forecast or view it is; the person; who reported it (`via`) |
| `evidence` | the passages of the post, word for word; several are allowed |
| `uncertain` | fields the post mentions but leaves unclear |

Every field is present in an answer; only `event`, `category`, `what` and `status` are always filled. All others may be null or `[]`.

**Measures.** `other` = something is measured but the list has no name for it (`what` says it). Null = nothing is measured. Where a post
does not say which kind it means, there is a general name: `exports`, `imports`, `sales`, `profit`, `price`. Code also reports a
measure that its own evidence contradicts (revenue, while the passage says "net kâr"). It reports; it does not correct.

**A view or a target price:** `category: analyst_view`, `metric: target_price` or `rating`, `status: opinion`, the institution in
`source.name`, the news agency in `source.via`, the old target as a number that means `previous`, the horizon as its `period`.
These use the existing fields, so the total stays 20.

## After the first trial

General rules only; none names a post, a company or a commodity of the trial.

- **Numbers** say how exact they are (`qualifier`), and a probability is a meaning of its own, so 83% odds are never read as a rate. A
  range is two numbers, `at_least` and `at_most`. One new measure: `shipment_volume`. A measure enters the list only when different
  posts need it; until then it is `other`.
- **The question** has four more rules: what is taken from the post stays in its language; every independent development, exception and
  expectation is a record, with or without a measure, while general background is none; a cause, a date and a place belong only to
  the development the post ties them to; a step is not the result (an offer is not a trade).
- **The gate** (`check.gate`): a record whose evidence, number, company or cause is not in the post does not go on to another agent. It is
  **held, never deleted**: `store.py` keeps it with its reasons, the trial writes it to `held.json`. The gate uses no list of names. It does **not** see a
  cause or a company of the same post in the wrong record, nor a plan recorded as done.

## The audit: judged against the post

Fixed on 2026-12-29, before any answer to the new question exists. Two sets of labels for the same ten posts differed on dates, on
splitting and on classes, so differing from a label is not the same as being wrong. A reader therefore judges every record
against its **post**. The reader is not told what the gate held back.

**A critical error** is something wrong that is recorded. A record can have several.

| Error | The record … | Possible only if |
|---|---|---|
| `company` | names a company the post does not name for this development | a company is recorded |
| `commodity` | names another commodity or another form of it | a commodity is recorded |
| `measure` | says another thing was measured, or the wrong direction (an offer as an import) | `metric` or `movement` is filled |
| `number 2` | has a wrong amount, qualifier ("38" for "more than 38") or meaning (a probability as a level) in its second number | that number is recorded |
| `unit 2` | has a wrong unit or currency in its second number | a unit or currency is recorded there |
| `cause` | gives a cause the post does not give for this development | a cause is recorded |
| `date` | has a wrong date, or the day of the announcement as the day it happened | a date is recorded |
| `status` | calls a plan, proposal, forecast, claim or view something that happened, or confuses these in another way | always |
| `unsupported` | says anything else that the post does not say | always |

**Not** a critical error: an empty field; one development in one record or in several; the same unit or name in another
language or spelling; a reasonable sector the post does not name; a year or a day that follows clearly from the day of publication.

**Important developments:** usually 3 to 6 a post, written down before any answer exists (`developments.json`), each with its passage. One
is covered when at least one record **without a critical error** states it, with the figure if `what` names one.

| Rate | Right (numerator) | Of (denominator) | Target |
|---|---|---|---|
| technical | posts with a usable answer | posts asked | ≥ 99% |
| precision | records without a critical error | records | ≥ 90% |
| coverage | important developments covered | all important developments, those of unusable answers too | ≥ 85% |
| number | numbers right in amount, qualifier and meaning | numbers recorded | ≥ 98% |
| unit | numbers right in unit and currency | numbers recorded with a unit or currency | ≥ 98% |
| company | records without that error | records with a company | ≥ 95% |
| commodity | records without that error | records with a commodity | ≥ 95% |
| status | records without that error | records | ≥ 95% |
| unsupported | records with `unsupported` or `cause` | records | ≤ 2% |
| measure, cause, date | records without that error | records that have the field | shown, no target |

- **Numbers are counted one by one.** Of five numbers with one wrong, four are right in the number rate; the whole record is still wrong in
  the precision.
- **Empty fields are in no rate.** A record without a company is not in the company rate. A rate without anything to count is "not measured".
- **Before and after the gate** stand side by side. After it, precision counts only the accepted records, and coverage counts only what they
  state, over the **same** denominator.
- **A target is reached only when both sides reach it.** Holding records back can never turn a missed target into a reached one.
- The gate is reported too: how many were held rightly, how many wrongly, and how many errors got through.

## The automatic score against labels

Kept unchanged for comparison with the first trial; it decides nothing. The qualifier is shown beside it and is in none of its totals.

A label is written beforehand from the post. It holds only what the post says; whatever is left out means "not in the post".

| In the post | In the answer | Outcome |
|---|---|---|
| no | empty | right; **in no rate** |
| yes | right | `correct` |
| yes | empty | `missed` |
| yes | different | `wrong` |
| no | filled | `invented` |
| unclear | marked `uncertain` | `kept` |
| unclear | filled as if certain | `guessed` |
| unclear | left out | `lost` |

Precision = correct ÷ everything recorded (correct, wrong, invented, repeated, guessed). Recall = correct ÷ everything the post says
(correct, wrong, missed). Ten labelled facts, all recorded right, are 100% however many fields stay empty; a post without a fact gives no
rate, not 100%.

**Two empty places are never an agreement**, in a field or in a part of one: a number without a currency in the post and in the answer
is not in the currency rate, and what only the answer has is shown beside the rate as invented. `other` (measure, category, the meaning
of a number) means that a list has no name, so it is no success either.

Reported separately: usable answers; each field; company, commodity and place names; numbers (the amount over all labelled numbers; unit,
currency and meaning where the amount is right and the post has them); status with its confusions, only where the post is clear;
evidence (word for word; covers the labelled passage); invented share; forced measures; repeated records. **Keeping unclear things unclear
is a measure of its own**: the share that was marked, by field, and beside it the marks set without a reason, so that calling everything
unclear does not look good.

Known weakness: it counts a right record as wrong or invented when the label splits a post differently or writes a unit in another
way. This is not repaired with word lists.

Limits: `what` is not scored, a person reads it. Names and causes are compared by words, so a label can list accepted forms
(`"Kurgu Bakır|Kurgu Copper"`). An "invented" fact can also be a gap in the label; `--details` lists each one for a second look.

## Repeats, versions and events

`store.py`, on a throwaway database only (no migration): the same address with the same text is stored once; another text is a new
version and the older one stays with its records; other sources of one event stay and get a link. The link rule is careful: at most three
days apart, same category, measure and status, a shared company or commodity, and the same facility or two equal numbers. It will miss
some pairs. Eye does not read a page twice, so today no changed version would reach this; who does that is undecided.

## Use (free, offline)

```bash
uv run python -m research_prototypes.radar_v5 request POSTS.json --per-call 5
uv run python -m research_prototypes.radar_v5 labels POSTS.json LABELS.json
uv run python -m research_prototypes.radar_v5 score POSTS.json LABELS.json ANSWERS.json --against OTHER.json --details
```

[Made-up samples](../research_prototypes/radar_v5/samples/) show the forms. Real posts, labels and answers stay in the data folder, never in git.

## Not done, not known

- The only file that can send a request is `trial.py`, and only with `--pay`: [the trial](RADAR_V5_TRIAL.md).
- Whether the changed question helps on posts it was not written from is **not measured**.
- The audit is only as good as its reader. A few records move a rate by several points, so counts stand beside every rate.
