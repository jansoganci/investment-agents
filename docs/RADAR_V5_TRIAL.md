# Radar v5: the real trial

2026-12-30 · **Closed.** Rounds 1 and 1b done; round 2 is not run, because Radar becomes a [searchable archive](RADAR_SEARCH.md). Record, critical errors and rates: [Radar v5](RADAR_V5.md#the-audit-judged-against-the-post).

## Rounds

| Round | Posts | What for | State |
|---|---:|---|---|
| 1 | 10 | does strict mode work; which mistakes does the question itself cause? | done, one and five posts a call |
| 1b | the same 10 | did the changes break something? No proof of quality: the question was changed after seeing them | done, one post a call |
| 2 | 30 others | the measurement that counts; the question is not changed any more | not run, 30 posts not picked |

Each paid round needs its own word from the owner.

**Round 1**, automatic score against one set of 78 labels, as the owner reported it (the raw answers were not read for this page):

| | One a call | Five a call |
|---|---:|---:|
| Usable answers | 100% | 100% |
| Precision · recall | 60.9% · 58.8% | 57.0% · 51.7% |
| Amount · unit | 80.0% · 81.4% | 70.9% · 81.6% |
| Commodity · status | 80.8% · 94.3% | 88.9% · 87.5% |
| Not in the labels | 22.8% | 26.2% |
| 3,000 posts a month | $6.16 | $5.04 |

These rates mix real errors with different choices of the labeller. Real ones were seen too: missed developments, a cause given to the wrong
event, an offer recorded as trade. **One post a call** is used from now on; `--way five` stays only so that round 1 can be repeated.

**Round 1b**, both rounds judged against the posts by Hermes, as reported (one reader, not blind, answers not read for this page):

| | Round 1 | Round 1b | Target |
|---|---:|---:|---:|
| Usable answers | 10 of 10 | 9 of 10 | 99% |
| Records without a critical error | 40 of 57 (70.2%) | 46 of 57 (80.7%) | 90% |
| Important developments covered | 25 of 58 (43.1%) | 33 of 58 (56.9%) | 85% |
| Status | 94.7% | 93.0% | 95% |
| Unsupported | 10.5% | 5.3% | 2% |
| 3,000 posts a month | $6.16 | $6.80 | $10 |

Recorded amounts, units, companies and commodities were all right. The gate held none of the 11 wrong records. The gains are within what
chance can give with so few records. Wrong causes fell most; five wrong measures were again the nearest name instead of `other`.

**When to stop** (as planned before the direction changed): if round 2 misses the targets, the question is not corrected a third time. A stronger model may be tried once on the
same 30 posts; if that fails too, the work stops.

## Before any answer

`run` refuses to ask while a post has no labels or no important developments. Both are fixed by the first answer; a later change
is named in the report. Who drafts them does not matter; that no answer has been seen does. The owner checks the draft in `sheet.md`.

`developments.json`, usually 3 to 6 a post, `[]` if it has none ([form](../research_prototypes/radar_v5/samples/developments.json)):
what a reader of this post must not miss, in a few words, with the passage word for word.

`labels.json` ([form](../research_prototypes/radar_v5/samples/labels.json)):

1. Read the whole post. One record for each development: what changed, was decided, is excepted, proposed or expected.
2. Write only what the post states. Leave the rest out: left out means "not in the post".
3. `category`, `status` and `evidence` are always given; the evidence is copied word for word and holds the numbers. A number needs `value` and `means`; `unit`,
   `currency` and `qualifier` only if the post has them (no `qualifier` = exact).
4. Forecasts, ratings and target prices get a record of their own, with `source`.
5. A measure that is not in the list is `other`. No nearest name.
6. If the post itself is unclear about a field, put the field's name into `uncertain`.
7. Several right spellings: `"Kurgu Bakır|Kurgu Copper"`. Nothing to record: `[]`. `null` means not labelled yet.

## Commands

On the machine with the system's database, after the pull request is merged and the folder updated. Everything but `--pay` is free.

```bash
uv run python -m research_prototypes.radar_v5.trial pick ~/radar-trials/v5-2 --count 30 --skip ~/radar-trials/v5-1
```

Fill `labels.json` and `developments.json`, then look at them together with the posts:

```bash
uv run python -m research_prototypes.radar_v5.trial sheet ~/radar-trials/v5-2
```

The plan and its worst case, free:

```bash
uv run python -m research_prototypes.radar_v5.trial run ~/radar-trials/v5-2
```

Paid:

```bash
uv run python -m research_prototypes.radar_v5.trial run ~/radar-trials/v5-2 --pay
```

The form for the reader: read `audit_one.md`, fill `audit_one.json` (`errors` of every record, a wrong number
with its place such as `"number 2"`; `recorded_by` of every development; `[]` = none):

```bash
uv run python -m research_prototypes.radar_v5.trial audit ~/radar-trials/v5-2
```

```bash
uv run python -m research_prototypes.radar_v5.trial report ~/radar-trials/v5-2
```

`report` writes `report.txt` (audit before and after the gate, then the automatic score), `details.txt` and `held.json`. It gives no audited
rate while one record or development is not judged. The folder of round 1 can still be reported and audited.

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
