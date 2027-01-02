# Agent 5: local reranker (package 7)

2027-01-02 · Package 7 of the [roadmap](agent-5-roadmap.md#7-local-reranker). Its condition is met: [no order of package 2 passed](AGENT5_ORDER.md#result-on-the-air-2027-01-02).

| Step | What | State |
|---|---|---|
| **7a** | this tool | **merged** into the Agent 5 branch ([#109](https://github.com/jansoganci/investment-agents/pull/109)). The audit found four faults, [corrected](#faults-the-audit-found); the final independent audit **passed** (2027-01-02) |
| **7b-1** | the code that loads and runs the real models, and the test of the machine ([document](AGENT5_RERANKER_RUNTIME.md)) | **written, tested with stand-ins for the libraries**; proposed. An audit found three faults, [corrected](AGENT5_RERANKER_RUNTIME.md#faults-the-audit-found), a second look is PENDING |
| 7b-2, 7b-3 | the environment, the download, a first run; the test of the machine on the Air with made-up texts | not started, not approved |
| 7c | the real 265 candidates on the Air | not started, not approved |
| 7d | audit and decision | not started |

**No real model was downloaded or run.** Whether either model helps, and whether the Air can carry it, is NOT VERIFIED. Agent 5, Radar, Eye, settings, schema and dependencies are unchanged.

## Purpose, and what it is not

A cross-encoder reads the question and a text together and gives one number: how well they fit. It does not know how many searches found a post, which is what sank the posts of a single search in
orders B and C. The tool asks whether the order by that number brings more related posts into the first 100.

It removes no post, calls none unrelated, sets no threshold, searches nothing, joins no scores (not with RRF, not of two models) and learns from no label. It changes no order in Agent 5.

```bash
uv run python -m research_prototypes.agent5_reranker --db COPY --record FILE --practice-dir DIR --out NEW_DIR \
  [--order-report FILE] [--runtime DIR --real-model E|F|E,F | --synthetic-worker FILE]
```

| Input | What it is |
|---|---|
| the first four | as in [package 1](AGENT5_REPLAY.md), with the same refusals |
| `--order-report` | package 2's `report.json`. Its `results` must fit its own `results_sha256`, and this run must have the same inputs and the same results. Without it nothing can pass |
| `--runtime` | the folder package 7b-2 will make: `env/bin/python`, `models/E/`, `models/F/`. Without it no model is scored, and the report says so |
| `--real-model` | which model may really run. Needed with `--runtime` and refused without it. A model that is not named is NOT RUN and not judged |
| `--synthetic-worker` | **tests only:** a script that makes scores up |

## The way of a run

```text
package 2's command (it runs package 1 first) ── not reproduced → stop
  → --order-report: its results fit its own checksum, and are the same as here? ── no → stop
  → the four orders once more: same candidates, same results? ── no → stop
  → one text for each candidate
  → inputs unchanged? ── no → stop            (nothing is scored before this line)
  → model E in a process of its own, twice; then model F, twice
  → every score checked → order E, order F → package 2's own counting
  → the four orders and the inputs looked at once more → report
```

| File | Task |
|---|---|
| `command.py` | the run and the report |
| `texts.py` | which part of a post is read |
| `models.py` | the two pinned models, their files, starting the worker, checking its answer |
| `scores.py` | scores to an order, the figures package 2 does not have, verdicts |
| `worker/worker.py` | the other process. Standard library only, nothing of the project |
| `worker/backend.py`, `worker/resources.py`, `watch.py`, `benchmark.py`, `samples.py` | package 7b-1, [described apart](AGENT5_RERANKER_RUNTIME.md) |

Packages 1 and 2 are used as they are. One thing changed there: `orders.measure` takes the names of the methods as a last, optional argument. Its results are the same to the letter (tested against a checksum
made before the change).

## What the model reads

Fixed before any result; the same for both models.

- **Question:** mine, letter for letter as in the record. The searches are never given: they are search language, and would reward the same words twice.
- **Text:** the title, a line break, and **one window of at most 900 characters** of the post's own text. One for every post, so a long bulletin gets no more chances than a short report.

| Rule in the report | When | Window |
|---|---|---|
| `whole_text` | the text has at most 900 characters | all of it |
| `best_search` | longer | around the passage of the search that ranks the post highest; of equal ranks, the search with the lower number |
| `later_search` | that search matched only the title, or its passage was not found again | the same, for the next best search |
| `title_only` | no search matched the text | the beginning |
| `not_located` | there was a passage but none could be found again | the beginning, **counted and shown** |
| `no_text` | the post has no text (missing and empty are the same to `find`) | the title alone |

- **The passage is looked for in the post's own letters.** `find` returns it with every gap as one space and "…" where it was cut, so gaps of any width are allowed and the "…" is taken off; letters, case and signs must
  be equal. Nothing is guessed.
- The same passage twice: the first place, counted. The window lies evenly around the passage, moves inward at either end of the text, and is cut between words where there is a gap.
- A post read only in part follows the same rules and is counted.
- **Not given:** Eye's sentence, address, source, day, rank, number of searches, labels, earlier results. The post's id is replaced by a made-up name.

**512 tokens** is the limit for question, title, text and special tokens together; 900 characters do not promise that. When it is too much, the text loses what stands furthest from the matching part. Question and title are
never shortened: if they alone are too long, the model is refused. The report counts shortened texts and those whose matching part was cut. The real tokenizer counts through the same function.

## Worker protocol

One JSON request on stdin, one JSON answer on stdout; no text touches the disk.

| Request | |
|---|---|
| `protocol`, `model`, `folder`, `max_tokens`, `batch_size` | technical; `folder` is where the model lies |
| `question` | |
| `pairs` | for each candidate `ref`, `title`, `body`, and `match`: where the matching part stands in `body`. `match` only steers shortening and is not for the model |

| Answer | |
|---|---|
| `synthetic`, `model` | who answered; both must be what was asked for |
| `scores` | `ref` and `score`, one for every candidate |
| `counters`, `seconds` | documents, batch size, tokens, longest input, shortened, matching part cut; load, tokenize, score |
| `about` | versions, peak memory; of a real model also device, precision and its own figures of time and memory |
| `warm`, `checks` | only if a real model was asked for them (`run`), which the test of the machine does |
| or `error` | one of a few fixed words |

- **Every batch is counted by itself:** one finite number for each of its texts, or `wrong_scores` at that batch and nothing more is asked. In the sum, one score too few in one batch and one too many
  in the next would fit and belong to other texts.
- **Any fault leaves that model without an order:** a score that is missing, extra, double, not a number, NaN, infinite or `true`; an answer that cannot be read; a crash; more time than allowed (600 seconds for the made-up worker, [300 for a real one](AGENT5_RERANKER_RUNTIME.md#stopping)). No half order, no
  second try, nothing in its place. The other model goes on.
- Equal scores: newer day, then higher id. Scores are not rounded and only compared within one model.
- **Twice, in two processes.** The report tells differences of scores, places, and members and places of the first 100. Another order in the first 100 is NOT MEASURABLE.

## The two models

| | E | F |
|---|---|---|
| Repository | [`ytu-ce-cosmos/modernbert-tr-reranker`](https://huggingface.co/ytu-ce-cosmos/modernbert-tr-reranker) | [`BAAI/bge-reranker-v2-m3`](https://huggingface.co/BAAI/bge-reranker-v2-m3) |
| Revision | `d6aabbe061f1bf6cb796e317ecb6d9b8f7b96c54` | `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` |
| Size | 149 million parameters, 597 MB | 568 million, 2,271 MB |
| Planned | PyTorch and Transformers, MPS, fp32 | the same, fp16 |
| Licence, own code | Apache-2.0, none needed | Apache-2.0, none needed |
| Language | trained on Turkish; the publisher warns that long texts and int8 lose quality | multilingual |

`models.py` names every file a model's folder may hold, with the checksum the publisher's page gives (read 2027-01-02, nothing downloaded). A missing, other or **additional** file is refused, so neither code nor pickled
weights can slip in.

## Verdicts

| | PASS | FAIL | NOT MEASURABLE | NOT RUN |
|---|---|---|---|---|
| Replay | package 1 passed | it is not the recorded run | an input does not fit | |
| Same as package 2's report | the report fits its own checksum; inputs and results equal | | anything else: everything stops before a score | no `--order-report` |
| Ranking | whole, valid, twice the same in the first 100 | | any fault | |
| Quality | package 2's rule: 44 of 48, and no post of a single search lost that today's first 100 holds | one of the two missed | | no valid ranking |
| Hardware | every figure valid and inside its limit | a valid figure breaks its limit | a figure is missing or not valid | synthetic, or no model ran |
| **Eligible** | all of the above | ranking valid, quality or hardware failed | anything else, and **always for synthetic scores** | |

Ends with 0 a real model is eligible, 1 none is, 2 refused or wrong usage, 3 NOT MEASURABLE. Labels are PROVISIONAL while answers of the owner are open; that stands apart from every verdict.
If none is eligible, today's order stays. A pass is a reason to try the order in package 9. It changes nothing by itself and does not open package 8.

**Described only, without a target:** places of the related posts that one search found and of those outside the first 100 in all four orders; posts of several searches kept and lost; unknown posts that came in; how
many posts two orders share in the first 100; and **pairs**: of all pairs of one related and one unrelated candidate, the share in which the related one stands higher in the final order. Equal scores get no half point, because the order decides
them too; such pairs are counted. Without both kinds there is no percentage.

## Measuring the machine

How each figure is taken and when a run is stopped: [7b-1](AGENT5_RERANKER_RUNTIME.md#measuring-the-machine).

Limits: 60 seconds **with loading**, 2 GB (2,000,000,000 bytes), no growth of swap, no scheduled job disturbed. Until every figure is there, hardware cannot pass.

**Valid** is a finite time above zero, a whole number of bytes (memory above zero, swap from zero on) and a real `true` or `false` for the jobs. NaN, infinite, negative, text, or `true` in place of a number
count as missing: never PASS. If another, valid figure breaks its limit, that is still FAIL.

| Figure | How |
|---|---|
| Cold start | from starting the process to its end, as the tool measures it. The files were just read for their checksums, so they may lie in the system's cache |
| Warm | a second pass in one process, in the test of the machine only |
| Load, tokenize, score; batch size, texts, tokens, shortened | from the worker |
| Peak memory | the **peak physical footprint** of the worker, as `/usr/bin/time -l` prints it. On Apple silicon processor and graphics share one memory, so the figure of PyTorch's MPS allocator is shown beside it and **never added**. If the footprint is smaller than what MPS alone holds, there is no figure |
| Process, added, system | the worker is a process of its own, so its whole footprint is what is added. Free memory of the system is not used: it moves with everything else |
| Swap | `sysctl vm.swapusage` before and after. The test of the machine first watches it for a minute while nothing runs; if it grows then, nothing is started |
| Jobs | the run log of Hermes for the time of the run |
| Disk, versions, revision, precision, device | files and worker |

## Privacy

- Only the given copy is read; the system's database is refused. All inputs are checked by checksum before the first score and at the end; a change ends in NOT MEASURABLE.
- The report holds post ids, counts, ranks, times, versions and checksums: no text, title, address, question, search or path. Its folder is new, outside every repository, and readable by its owner only.
- The worker gets an environment of its own with none of our variables, and its stderr is thrown away. Errors are fixed words.
- **Network:** libraries are told to stay offline and to send no telemetry, and Python in the worker refuses connections and name lookups. This is **not** a wall of the operating system: compiled code could go round it. Whether a
  real run needs one is open.
- Nothing downloads, and nothing allows code from a model's repository.

## Tested, and not

- **Tested on made-up posts:** texts, tokens, scores, verdicts, every fault of a worker, privacy, and the whole command as a process with 265 candidates from ten searches.
- **Not tested:** any real model, tokenizer, MPS, time, memory, the real 265 candidates. Since 7b-1 the worker has both models built in, tested with stand-ins for the libraries only.

## Faults the audit found

2027-01-02, on `fa7ad01`. Each was shown on that code first and has tests that failed there.

| Fault | Before | Now |
|---|---|---|
| Scores counted only in the sum of all batches | [10] for two texts, then [30, 40, 50] for two: accepted, scores on the wrong texts | `wrong_scores` at the first batch |
| `--order-report` believed without looking at its results | emptied results with the old checksum: PASS | NOT MEASURABLE, nothing scored |
| The four orders looked at only after scoring | four calls of the worker, then the stop | no call |
| Impossible figures of the machine | NaN seconds, −1 bytes, `"false"` for the jobs: PASS | NOT MEASURABLE |

No earlier result is touched: only made-up scores had been used.

## Limits

- **One question, used for improving.** A pass proves nothing general.
- **The target can punish a good order.** 183 candidates have no mark. If more than about a third of them are related, more than 109 related posts compete for 100 places, and even a perfect order is not expected to hold 44 of the
  known 48. The target stays; the pairs show whether a model that misses it can still tell related from unrelated.
- **The marks lean towards words.** They come from word searches and a few random posts, so a related post in other words is likelier to be unknown. The pairs inherit that.
- One window can miss a second development in the same bulletin. That is the price of equal chances.
- Whether sorting, reading or the answer would be better is not asked here; it belongs to package 9.

## Next: 7b-2, 7b-3 and 7c, each on the owner's word

1. **7b-2, 7b-3:** the environment and the pinned files in a folder outside the repository, then time and memory on the Air with made-up texts, at an hour without scheduled jobs
   ([commands](AGENT5_RERANKER_RUNTIME.md#installation-and-first-run-future-each-needs-approval)). If F needs more than 2 GB there, its hardware is FAIL.
2. **7c:** the real run, for reference only:

   ```bash
   cd ~/radar-trials/agent5-reranker
   uv run python -m research_prototypes.agent5_reranker \
     --db ~/radar-trials/search-copy.sqlite \
     --record ~/radar-trials/agent5-coal.json \
     --practice-dir ~/radar-trials/search-practice \
     --order-report ~/radar-trials/agent5-order-report/report.json \
     --runtime ~/radar-trials/reranker-runtime --real-model E,F \
     --out ~/radar-trials/agent5-reranker-report
   ```

**Way back:** delete `research_prototypes/agent5_reranker/` with its tests, and the runtime folder once there is one. Nothing else knows the tool.
