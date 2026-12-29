# Radar v5: the simplified record and how it is measured

2026-12-29 · Schema [approved](../DECISIONS.md). **A prototype in `research_prototypes/radar_v5/`: nothing in the system imports
it, no model has been called, and the running system, `extract.v4` and all stored records are unchanged.**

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
| `numbers` | value, unit, currency, meaning (level, change, total, limit, previous, other), period or horizon |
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

## Measuring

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

- The only file that can send a request is `trial.py`, and only with `--pay`, after all labels are in. It has not been used: [the trial](RADAR_V5_TRIAL.md).
- Accuracy on real posts, token use and cost are not measured. DeepSeek's strict mode has not been tried; the form follows its documentation.
- One post and five posts a call use the same instructions and the same schema; only the number of posts differs.
