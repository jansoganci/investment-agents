# Agent 5: offline replay (package 1)

2027-01-02 · **Merged into the Agent 5 branch ([#107](https://github.com/jansoganci/investment-agents/pull/107)), audited independently, and passed on the Air** ([result](#result-on-the-air-2027-01-02),
owner's report). Package 1 of the [roadmap](agent-5-roadmap.md#1-offline-replay). A first audit found six damaged inputs that passed; they are [refused now](#what-must-fit-together).

It runs the searches of the recorded coal question again, on the same copy of the database, and asks no model. First it must reproduce the recorded run exactly. Only then does it say
what became of every post known to be related, and where the lost ones stood.

```bash
uv run python -m research_prototypes.agent5_replay --db COPY --record FILE --practice-dir DIR --out NEW_DIR
```

| Input | What it is |
|---|---|
| `--db` | the **copy** the record was made on |
| `--record` | what `agents.interpretation --record` wrote |
| `--practice-dir` | the folder of the [search trial](RADAR_SEARCH_TRIAL.md): `results.json`, `marks/china_coal.json`, `owner.json` |
| `--out` | a folder that does not exist yet; it gets `report.json` and `report.txt` |

All four are needed; nothing is taken in place of a missing one.

## What must be the same

Checked in this order. At the first difference it says where, in numbers only, ends with FAIL and analyses nothing; the marks are not even read.

1. The archive: number of posts, first and last day.
2. For every search of both rounds, in the recorded order and period, with today's `find`: the number of posts, then **which** posts.
3. `trail`: every post, in the order the searches met them.
4. `sifted`: the posts sorting saw, the best of each search in turn. The limits are `interpretation.max_sifted` and `max_read` in `settings.yaml`.
5. The total and the day of every post.

Both lists are built from the searches alone and only then held against the record. They are two different orders and are checked apart.

## What must fit together

The same posts in the same order do not yet make a whole record. Before anything is counted, its parts must follow from each other the way one run of Agent 5 writes them. Otherwise it is
NOT MEASURABLE, and the reason names the part.

| Part | Must fit |
|---|---|
| Model calls | kind, number and order: `plan`, `more`, one `sift` for every 25 posts sorted, `pick` only if more posts were let through than may be read, `read` only if any was, `check` only if a claim came past the code checks, `interpret` only if a claim is shown |
| `read` | only posts sorting let through, and as many as the limit allows |
| `claims`, `dropped_claims` | a shown claim stands on a post that was read; a removed one may name another post only if it was removed for its number, its place or that very fault |
| Stage of every post | follows from `sifted`, `read`, `claims` and `dropped_claims`. A post with one shown and one removed claim counts as shown |
| `owner.json` | asks about exactly the posts the trial asked about: the one drawn at random, made again from the trial's `seed`, and every post the reader was unsure of |

- **No fixed number of calls.** A run that found nothing, judged everything unrelated, read everything without choosing or had every claim removed is a whole run and can pass.
- **An open answer is not a missing one.** `null` in `owner.json` is valid and keeps the report PROVISIONAL. A question that is gone from the file is a fault.
- **A record without any search** is a real way out of Agent 5 too, but leaves nothing to run again: NOT MEASURABLE.
- If the marks were changed after the trial wrote `owner.json`, the two no longer fit and the result is NOT MEASURABLE.
- This shows that a record is whole, not that it is true: somebody who changes every part to match is not noticed.

## What the report says

- Each post known to be related: how far it came, in how many searches it was found, its rank in each, its place in both lists, and whether only the second round brought it.
- Those outside the first 100, and the 32 found and 16 missed by the old search, apart.
- What only the second round brought, related or not.
- Calls and tokens for each kind of call.
- The numbers reported on 2026-12-30 (5,593 · 265 · 100 · 48 · 35 · 13 · 44,397) beside those counted now. They are for information and decide nothing.

**Which posts are related** comes only from the trial's marks, with the owner's answers in place of the reader's. It is never read out of Agent 5's record. A post without a mark is
**unknown**, not unrelated. While answers of the owner are open, the report says PROVISIONAL.

| Ends with | Meaning |
|---|---|
| 0 · PASS | the replay is the recorded run, and everything could be counted |
| 1 · FAIL | it is not the recorded run |
| 2 | a path was refused or the command is wrong; nothing was written |
| 3 · NOT MEASURABLE | an input is missing, incomplete, for another question, period or copy, or contradicts itself. The replay itself may still say PASS |

PASS says that the replay can be trusted. It says nothing about how good Agent 5 is.

## What it does not touch

- **The system's database is refused**, also through a link or a hard link, and where `settings.yaml` puts it even if `DATA_DIR` names another place. The copy is opened read-only, and SQLite
  writes nothing beside it. A copy with an unfinished `-wal` file is refused.
- **The report** holds post ids, counts, ranks, days of the period, tokens and checksums of the inputs. No text, title, address, search or path. It goes to a new folder outside every git
  repository and outside the inputs. An unforeseen error names only its kind.
- Agent 5, Radar, Eye, settings and the database are unchanged, and nothing in the system knows this tool. To remove it, delete `research_prototypes/agent5_replay/` and its tests.

It uses `find` as it is now. If `find`, or the version of SQLite, orders equal posts differently one day, the replay fails instead of giving other numbers; the report names the SQLite version.

## Result on the Air, 2027-01-02

Hermes's report, given by the owner; the files were not read here. **PASS**, exit 0, 1.153 seconds, no model call, the checksums of all five inputs unchanged. The labels are **PROVISIONAL**: 109 posts
marked, 7 answers of the owner open.

| | Number |
|---|---:|
| Posts · searches · different candidates | 5,593 · 10 · 265 |
| Known related posts | 48 |
| … in the first 100 · outside | 35 · 13 |
| The first 100: related · unrelated · unknown | 35 · 10 · 55 |
| The 13 outside: found by several searches · by one | 10 · 3 |
| Candidates only the second round brought · related among them | 170 · 46 |
| Tokens of the recorded run: all · `sift` · `pick` | 44,397 · 21,511 · 6,563 |

- **The second round carried the question:** without it, 2 of the 48 would have been candidates.
- **10 of the 13 losses stood in several searches**, which taking turns does not reward. Whether another order brings them back is [package 2](AGENT5_ORDER.md).
- More than half of the first 100 have no mark and count as unknown.

## On the Air (each run on the owner's word)

The branch goes into a folder of its own; `DATA_DIR` is **not** set to the copy's folder, or the copy counts as the
system's database and is refused.

```bash
cd ~/radar-trials/agent5-replay
uv run python -m research_prototypes.agent5_replay \
  --db ~/radar-trials/search-copy.sqlite \
  --record ~/radar-trials/agent5-coal.json \
  --practice-dir ~/radar-trials/search-practice \
  --out ~/radar-trials/agent5-replay-report
```
