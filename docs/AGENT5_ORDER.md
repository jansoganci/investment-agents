# Agent 5: order of the candidates (package 2)

2027-01-02 · **Written and tested on made-up data. Not run on the real record: the run on the Air is PENDING, and so is an independent audit.** Package 2 of the
[roadmap](agent-5-roadmap.md#2-order-of-the-candidates).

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

## On the Air (PENDING, on the owner's word)

The branch goes into a folder of its own; `DATA_DIR` is **not** set to the copy's folder. The inputs are those the replay passed with; take their names from that run.

```bash
cd ~/radar-trials/agent5-order
uv run python -m research_prototypes.agent5_order \
  --db ~/radar-trials/search-copy.sqlite \
  --record ~/radar-trials/agent5-coal.json \
  --practice-dir ~/radar-trials/search-practice \
  --out ~/radar-trials/agent5-order-report
```
