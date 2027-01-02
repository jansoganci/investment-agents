# Agent 5: order of the candidates (package 2)

2027-01-02 · **Merged into the Agent 5 branch ([#108](https://github.com/jansoganci/investment-agents/pull/108)), audited independently, and run on the Air: no order passes, today's stays**
([result](#result-on-the-air-2027-01-02), owner's report). Package 2 of the [roadmap](agent-5-roadmap.md#2-order-of-the-candidates).

Agent 5 found all 48 known related posts of the coal question, but 13 of them stood outside the first 100 that sorting sees ([what is known](AGENT5_REPLAY.md#result-on-the-air-2027-01-02)).
This tool puts the **same** candidates into four orders and counts which related posts each brings into the first 100. It asks no model and changes nothing in Agent 5 or Radar.

```bash
uv run python -m research_prototypes.agent5_order --db COPY --record FILE --practice-dir DIR --out NEW_DIR
```

The four inputs, everything that is refused and everything that may be written are those of the [offline replay](AGENT5_REPLAY.md), whose code is used as it is. The replay runs first. If it does
not pass, no order is made.

## The four orders

| | Order | Rule |
|---|---|---|
| A | in turn, as today | the best of every search, then the second of every search … |
| B | all searches as one | one question to `find` with all recorded searches; it puts each in brackets of its own, joins them with OR and orders by BM25 |
| C | RRF, k = 60 | the sum of 1 / (60 + rank) over the searches that found the post; ranks start at 1, a search that lacks it adds nothing |
| D | first 5 of every search, then RRF | the first 5 posts of every search go on top, in the order of their RRF score; the others follow by RRF |

**Fixed before any result was seen, and not tuned:**

- Searches, period, copy, candidates and the limit of 100 are those of the record. Every order must hold exactly the same candidates, each once; otherwise nothing is compared.
- Equal scores are ordered as `find` orders them: the newer day first, then the higher id. RRF scores are exact fractions, so rounding neither makes nor hides a tie.
- If the kept posts of D ever were more than the limit, the lowest RRF scores among them would fall out. Ten searches keep at most 50.
- If several orders pass, the simplest is recommended: A, then B, C, D.

## When an order passes

Both must hold, against the posts **known** to be related:

1. At least 44 of the 48 are in the first 100. Should open answers of the owner change the 48, the same share counts, rounded up, and the report shows the number needed.
2. No related post that today's first 100 holds, and that only one search found, is lost.

| Ends with | Meaning |
|---|---|
| 0 · PASS | at least one order passes; the simplest is **recommended**, nothing is changed |
| 1 · FAIL | all four were measured and none passes: today's order stays. The condition of package 7 is then met; nothing of it starts by itself |
| 2 | a path was refused or the command is wrong; nothing was written |
| 3 · NOT MEASURABLE | the replay did not pass, an order holds other candidates, a second run differs, or an input changed meanwhile |

The state of the labels stands apart from the verdict: PROVISIONAL while answers of the owner are open, otherwise FINAL.

## What the report says

For each order: related, unrelated and unknown posts in the first 100; related posts gained and lost against A, with their ids; the related posts of one search kept and lost; how many of today's
losses come back; the posts the old search found and missed, apart; unknown posts that came in; and the related posts in the first 10, 20 and 50, which are described only and have no target.

- **A post without a mark is unknown, never unrelated.** In the coal run that is about half of the first 100, so an order that brings in unknown posts may be better or worse than it looks.
- **Sameness:** everything is made twice, the second time on a new index. `results_sha256` is the same in every run on the same inputs; the seconds stand apart from it.
- Only post ids, counts, percentages, seconds and checksums are written: no text, title, address, search or path.

## Limits

- **One question, used for improving.** A PASS here is a reason to try the order in package 9, no proof.
- Nothing says whether sorting, reading or the answer would be better with another order: that needs model calls and belongs to package 9.
- The seconds of an order leave out opening the copy and searching, which are shown once for all.

## Result on the Air, 2027-01-02

Hermes's report, given by the owner; the files were not read here. The run worked; **the orders did not: FAIL**, exit 1, 7.724 seconds, no model call, twice the same, the checksums of all five inputs
unchanged, production untouched. Labels **PROVISIONAL**: 109 posts marked, 7 answers of the owner open. 5,593 posts, 10 searches, 265 candidates: 48 related, 34 unrelated, 183 unknown.

| Related posts of 48 in the first | 10 | 20 | 50 | 100 | Found by one search, kept of today's 5 | |
|---|---:|---:|---:|---:|---:|---|
| A · in turn, as today | 4 | 9 | 20 | **35** | 5 | FAIL |
| B · all searches as one | 9 | 17 | 35 | **40** | 0 | FAIL |
| C · RRF | 10 | 15 | 32 | **40** | 0 | FAIL |
| D · first 5, then RRF | 8 | 13 | 29 | **41** | 2 | FAIL |
| needed | | | | 44 | 5 | |

- **Eight related posts were found by one search only**, the other 40 by several. Today's first 100 holds five of the eight: 1521, 4229, 4345, 4674, 5154. B and C lose all five, D loses 1521, 4229 and 4345.
- **Outside the first 100 in all four orders:** 2893, 4446, 4515.
- **Why B and C lose them (code):** both add up over the searches, so a post found often beats one found once. The joined BM25 score is the sum of the scores of the single searches.
- `results_sha256`: `ee6d8abee4c4f339d76cd69ddfc609f8b83b3e500b00e3b12b5c6cf318cb026f`.

The condition of [package 7](AGENT5_RERANKER.md) is met.

## On the Air (each run on the owner's word)

The branch goes into a folder of its own; `DATA_DIR` is **not** set to the copy's folder. The inputs are those the replay passed with; take their names from that run.

```bash
cd ~/radar-trials/agent5-order
uv run python -m research_prototypes.agent5_order \
  --db ~/radar-trials/search-copy.sqlite \
  --record ~/radar-trials/agent5-coal.json \
  --practice-dir ~/radar-trials/search-practice \
  --out ~/radar-trials/agent5-order-report
```
