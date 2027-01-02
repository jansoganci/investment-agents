# Agent 5: running the real reranker models (package 7b-1)

2027-01-02 · Second part of [package 7](AGENT5_RERANKER.md). What is compared and how it is judged stands there; here is how a real model is loaded, run, watched and stopped.

| | State |
|---|---|
| The code: real models, tokenizer, watching, test of the machine | **IMPLEMENTED** |
| The same with stand-ins for PyTorch and Transformers | **SYNTHETICALLY TESTED** |
| Either real model, either real tokenizer, the packages together | **REAL MODEL NOT TESTED**; nothing was downloaded or installed |
| Time, memory, swap, scheduled jobs | **M2 AIR NOT VERIFIED** |
| Agent 5, Radar, Eye, settings, schema, the project's dependencies, the Air | **PRODUCTION UNCHANGED** |

Each further step needs the owner's word: **7b-2** the installation and a first run, **7b-3** the test of the machine on the Air, then 7c.

## Two processes

```text
the project's Python (no torch)                         a Python of its own: RUNTIME/env
command.py   the 265 real candidates  ─┐
                                       ├ models.py ── watch.py ── stdin/stdout ── worker.py ── backend.py ── one model on MPS
benchmark.py 265 made-up texts        ─┘  files,      memory, swap,               protocol,    loading,
                                          checksums,  time, stop                  batches,     tokens, scores,
                                          lock                                    shortening   own figures
```

| File | Task |
|---|---|
| `worker/backend.py` | the two models: environment, loading, tokens, scores |
| `worker/resources.py` | footprint of a process and swap, as macOS gives them |
| `worker/requirements.txt` | the packages of the worker's environment |
| `watch.py` | runs the worker, watches it, stops it |
| `benchmark.py`, `samples.py` | the test of the machine and its made-up news |

Two things are needed before a real model runs: `--runtime DIR` **and** `--real-model E`, `F` or `E,F` (`benchmark` takes one only). One alone is refused. A model that was not named is NOT RUN and need not be installed.
The made-up worker of the tests cannot reach this path, and missing files are never replaced by it.

## The real models

| | E | F |
|---|---|---|
| Repository, revision | `ytu-ce-cosmos/modernbert-tr-reranker` `d6aabbe061f1bf6cb796e317ecb6d9b8f7b96c54` | `BAAI/bge-reranker-v2-m3` `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` |
| Class | `ModernBertForSequenceClassification` | `XLMRobertaForSequenceClassification` |
| Precision, device | fp32, MPS | fp16, MPS |
| Special tokens around a pair | 3, expected from its kind, **NOT VERIFIED** | 4 |
| Publisher's own scores | none published | "what is panda?": −8.1875 and 5.26171875 |

The worker refuses, each with a fixed word and before the weights are read where that is possible: another key, repository, revision, precision or device; a `config.json` of another kind, with more than one label or with code of its own;
another Mac, Python or package version; no MPS. After loading: missing, additional or misfitting weights, another class, a single weight elsewhere or in another precision, a slow tokenizer, another number of special tokens.
The project has already refused missing, additional, changed or linked files.

**How it is loaded.** `local_files_only`, no code from the repository, safetensors only, attention `sdpa`. Each tensor is read and converted by itself (read in the source of Transformers 4.57.6), so F never stands in memory in fp32 as a whole.
For a moment the largest tensor can exist twice: F's table of words is about 1 GB in fp32 and 0.5 GB in fp16. That moment counts in the peak. Then the model moves to MPS, is switched to `eval`, and is waited for.

**No fallback.** The variable that lets PyTorch do missing operations on the processor is set to off; such an operation ends in `runtime_unsupported`. The precision is never changed.

## Tokens

- Question and text go in as a **pair**, in the form each tokenizer has for that, filled up to the longest of the batch. Shortening by the library is off: the text was shortened before, in the open, [around its matching part](AGENT5_RERANKER.md#what-the-model-reads).
- The limit is 512 with special tokens. Each text is counted with the same call that later makes the batch. **If a batch holds another number than was counted, nothing is scored** (`wrong_tokens`).
- Only `input_ids` and `attention_mask` are accepted; a missing one, or one more, is refused. So each text is encoded twice, once to count and once in its batch: that is the price of the comparison.

## Scores

One raw number for each pair, before any sigmoid; **higher is more relevant**. That is what both publishers' examples do. Batches of 8 in a fixed order, 265 texts make 33 and one of 1. No gradients. Each batch must come back as
(texts, 1), in the model's own precision, from MPS, finite. Otherwise the model gives nothing at all: no half order, no second try. Scores are not rounded, and never compared between the models.

F's numbers in fp16 are coarse (steps of 0.004 between 4 and 8), so equal scores can occur; the newer day, then the higher id decides, as before.

## The worker's environment

Separate from the project; [`requirements.txt`](../research_prototypes/agent5_reranker/worker/requirements.txt) is its whole list. `pyproject.toml` and `uv.lock` stay as they are.

| Package | Why this version |
|---|---|
| `torch` 2.14.1 | a wrong matrix product on M1/M2 is corrected from 2.14.0 on, wrong sums and means in quick succession from 2.13 on; E uses a mean. Needs macOS 14 |
| `transformers` 4.57.6 | the version E was saved with. Version 5 rebuilt the tokenizers |
| `tokenizers` 0.22.2, `safetensors` 0.8.0 | inside the range 4.57.6 asks for |
| `huggingface-hub` 0.36.2, `numpy` 2.5.5 | needed by the others |

**NOT VERIFIED:** that these versions work together, and what else they bring along. Written from the packages' pages; no installer was asked. The worker refuses other versions of the first four. No checksums of packages are given, because
none were made: 7b-2 should record them when it installs. `sentencepiece` and `accelerate` are not needed for this way of loading.

**Known open faults of PyTorch on MPS** (its public issue list, read 2027-01-02), which a score does not show by itself:

- [170837](https://github.com/pytorch/pytorch/issues/170837): BERT-like models in batches can differ on MPS. F is of that family.
- [199680](https://github.com/pytorch/pytorch/issues/199680), [132086](https://github.com/pytorch/pytorch/issues/132086): wrong results when memory runs short.

Against them: the limit of memory, two processes, the same text in several batches, other neighbours in a batch, F's published scores. **Recommended for 7b-2, needs its own approval:** the same made-up texts once on the processor in fp32, as a reference.
No such mode exists in the code, and nothing switches to it.

## Measuring the machine

| Figure | Where it comes from |
|---|---|
| Cold start | from starting a fresh process to its end: Python, packages, loading, tokens, scores. Limit 60 s. **A second process is not "warm"**; it is a second cold start with the files probably still in the system's cache |
| Warm | the loaded model does the same 265 once more, in the second process of the test. Never mixed with cold |
| Import, reading, moving to MPS, tokens, scoring | inside the worker. MPS works behind the program's back, so it is waited for (`synchronize`) before a clock is read |
| Peak memory | the **highest physical footprint** of the process since its start, from macOS. Limit 2,000,000,000 bytes. On a Mac the function gave the same figure to the byte as `/usr/bin/time -l` |
| Beside it, never added | highest resident size; what MPS holds now, and what its driver holds |
| Swap | of the whole machine, before the first and after the last process |
| Scheduled jobs | **unknown to the tool.** Only the owner can say it |

**Blind spots.** Whether the footprint holds the memory of MPS is not verified. If it is smaller than what the MPS driver alone reports, there is no figure and no PASS. From outside the worker is looked at four times a second, so a stop can come late by that much; the peak itself is the
system's own. The files are read for their checksums just before, so the disk is hardly measured. macOS 14 or later is needed; the Air's version is to be looked up.

## Stopping

| Stop | At | Hardware |
|---|---|---|
| swap grows by anything | at once | FAIL |
| memory of the worker | 4,000,000,000 bytes (`--stop-memory`, 2 to 8 billion) | FAIL |
| time of one process | 300 s (`--stop-seconds`, 60 to 600) | FAIL |
| the figures cannot be read | four looks in a row; for swap before the start: at once | NOT MEASURABLE |
| Ctrl-C or `kill` | at once | NOT MEASURABLE |

- The stops lie above the limits on purpose, so that a model that misses a limit can still be measured.
- One model, one worker, never two: a lock on the folder of the models. After a stop the comparison does not start the next model. Nothing is tried again or tuned.
- The worker and whatever it started are ended, first politely, then by force. If the project's process is killed the hard way, the worker notices within a second or two and ends itself; after 660 seconds the system ends it in any case.
- MPS itself may not take more than the same amount (`out_of_memory`, NOT MEASURABLE). The system's own protections are not touched. Threads on the processor: 4 (`--threads`, 1 to 8).
- Nothing is installed in the background, no macOS setting, launch agent or Hermes job is changed.

## The test of the machine

Made-up Turkish market news only. It needs no database, record, label, report or archive, and sends nothing. 265 candidates in the real size: short, long and empty ones, bulletins with the matter at their end, several matters in one,
tables near 512 tokens, the same text under several names.

```text
files and checksums → 60 s of watching swap while nothing runs → process 1: the cold start, nothing else
  → process 2: the same again, then warm in another order, then a few obvious questions → report
```

| `outcome` | What to do |
|---|---|
| `measured` | read the verdict |
| `files` | the files or the Python are missing or not the pinned ones |
| `runtime` | the environment does not fit: packages, macOS, MPS |
| `worker` | the model failed: loading, tokens, scores, crash |
| `invalid` | the machine was not quiet, or two runs gave another order |
| `stopped`, `interrupted` | see above |

**Hardware can never pass in this run**, because the scheduled jobs are unknown. The owner looks at the log of Hermes and says so with the second form of the command; only then is it PASS or FAIL. The report stays unchanged.

Described without a target: the obvious questions, F's published example, differences between processes, neighbours and batches. They say whether the model is **wired up** rightly, and nothing about its quality with real news.

## Privacy and offline

| Enforced by the code | Left to whoever runs it |
|---|---|
| the worker learns question, texts and made-up names; no label, rank, number of searches, earlier result or real id | the real questions and texts are in the worker's memory; a system crash report could hold some of it |
| texts go through a pipe, never into a file, a log, a report or an error; output of the libraries is thrown away | |
| empty environment: no key, no token, no folder of the user's libraries | |
| offline and no-telemetry switches; Python in the worker refuses connections and name lookups | **this is no wall of the operating system:** compiled code could go round it. Turning Wi-Fi off for the first run is the simple answer |
| no code downloads or installs anything | the download itself, once, by hand |

## Installation and first run (future, each needs approval)

**Not run yet.** On the Air, in the folder of this branch. About 2.9 GB for both models (E 0.6, F 2.3) and an estimated 0.6 to 1 GB for the environment.

```bash
R=~/radar-trials/reranker-runtime && mkdir -p $R/models
uv venv --python 3.12 $R/env
uv pip install --python $R/env/bin/python --only-binary :all: -r research_prototypes/agent5_reranker/worker/requirements.txt
uv pip freeze --python $R/env/bin/python > $R/installed.txt
```

The files of one model, with the pins taken from the code (here E; for F change the letter):

```bash
K=E; uv run python -c "
from research_prototypes.agent5_reranker.models import MODELS
m = MODELS['$K']
for f in m.files: print(f'https://huggingface.co/{m.repository}/resolve/{m.revision}/{f}', f)" |
while read -r url file; do curl -fL --create-dirs -o "$R/models/$K/$file" "$url"; done
```

Not with `hf download --local-dir`: it leaves a folder of its own, which the tool refuses. The tool looks at every checksum before each run.

```bash
uv run python -m research_prototypes.agent5_reranker.benchmark --runtime ~/radar-trials/reranker-runtime --real-model E --out ~/radar-trials/reranker-machine-E
```

Then, after a look at the log of the scheduled jobs for that time:

```bash
uv run python -m research_prototypes.agent5_reranker.benchmark --report ~/radar-trials/reranker-machine-E/report.json --jobs undisturbed
```

Start with E, the smaller one. F only after E ended without a stop. Choose an hour without scheduled jobs. Ends with 0 PASS (second form only), 1 FAIL, 2 refused, 3 NOT MEASURABLE.

**Way back:** delete `~/radar-trials/reranker-runtime`. The code knows no other place, and nothing else uses it.

## Tested, and not

- **With stand-ins:** every refusal above, both precisions, the order of loading, 512 tokens to the token, 265 texts in 34 batches, every bad batch, cold and warm apart, every stop, leftover processes, both commands as they will be called.
- **With real processes on a Mac, without a model:** footprint, swap, stopping for memory and time, ending a worker and its children.
- **Found on the way:** a request larger than the system's pipe (64 KB; 265 texts are more) was cut off when the worker was slow to read, and both sides waited until the time limit. Corrected, with a test.
- **Not tested:** everything in the third and fourth line of the first table.
