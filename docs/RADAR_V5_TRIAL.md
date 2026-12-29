# Radar v5: the real trial

2026-12-29 · Prepared, **not run**: no model was asked and nothing was paid. Record and measuring: [Radar v5](RADAR_V5.md).

**Question:** does DeepSeek Flash (thinking off, strict mode) record posts correctly, and is one post a call better than five?

## Two rounds

| Round | Posts | Calls | What for |
|---|---:|---|---|
| 1 | 10 | 10 + 2 | does strict mode work at all; which mistakes does the question itself cause? The question may be changed afterwards |
| 2 | 30 others | 30 + 6 | the measurement that counts; the question is not changed any more |

Ten posts show large faults, not differences of a few points. Round 2 takes unseen posts (`--skip` the folder of round 1). It needs its own word
from the owner.

**Proposed rule for the choice, fixed beforehand:** one post a call, unless five are at most 2 points worse in precision and in recall, and
do not record a plan, proposal or forecast as happened more often. By calculation one post a call
costs only about $2 a month more (100 posts a day, peak price); the trial measures it.

## Labels first

`run` refuses to ask while a post has no label, and the labels are fixed by the first answer. Who drafts them does not matter; that no
DeepSeek answer has been seen does. The owner checks the draft in `sheet.md`: a label is only as good as that check.

1. Read the whole post. One record for each development of one measure: what changed, was decided, is proposed or expected.
2. Write only what the post states. Leave the rest out: left out means "not in the post".
3. `category`, `status` and `evidence` are always given; the evidence is copied word for word and holds the numbers. A number needs `value` and `means`; `unit` and
   `currency` only if the post has them.
4. Forecasts, ratings and target prices get a record of their own, with `source`.
5. A measure that is not in the list is `other`. No nearest name.
6. If the post itself is unclear about a field, put the field's name into `uncertain`.
7. Several right spellings: `"Kurgu Bakır|Kurgu Copper"`. Nothing to record: `[]`. `null` means not labelled yet.

Form: [made-up labels](../research_prototypes/radar_v5/samples/labels.json).

## Commands

On the machine with the system's database, after the pull request is merged and the folder updated. `pick`, `sheet`, `run` without `--pay` and `report` are free.

```bash
uv run python -m research_prototypes.radar_v5.trial pick ~/radar-trials/v5-1
```

Fill `labels.json`, then look at posts and labels together:

```bash
uv run python -m research_prototypes.radar_v5.trial sheet ~/radar-trials/v5-1
```

The plan and its worst case, free:

```bash
uv run python -m research_prototypes.radar_v5.trial run ~/radar-trials/v5-1
```

Paid. First one call alone, because strict mode has never been tried; then the rest:

```bash
uv run python -m research_prototypes.radar_v5.trial run ~/radar-trials/v5-1 --pay --calls 1
```

```bash
uv run python -m research_prototypes.radar_v5.trial run ~/radar-trials/v5-1 --pay
```

```bash
uv run python -m research_prototypes.radar_v5.trial report ~/radar-trials/v5-1
```

## Money and safety

- At most $0.30 a call and $0.60 a folder, both in the worst case, and never above the monthly AI limit. No option raises these. The spend
  goes into the same record as the earlier trials.
- It stops at a refused request or a lost connection, when the very first answer is unusable, after three unusable calls in a row, when
  DeepSeek reports thinking although it is off, and when a call costs more than its worst case. Started again, it goes on with what is left. A
  post whose answer was kept, even an unusable one, is not asked again.
- The system's database is opened read-only. Nothing is stored in it, no switch is touched, Eye and Radar are not involved.
- The folder holds whole posts: outside the repository, never in git.

Posts are picked between 300 and 12,000 characters, because longer ones are hard to label completely. Long bulletins are therefore **not**
covered by this trial.
