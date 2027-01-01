# Agent 5: offline replay (package 1)

2027-01-02 · **Written and tested on made-up data. Not run on the real record: the check on the Air is PENDING, and so is a separate audit.** Package 1 of the
[roadmap](agent-5-roadmap.md#1-offline-replay).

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
4. `sifted`: the posts sorting saw, the best of each search in turn. The limit is `interpretation.max_sifted` in `settings.yaml`.
5. The total and the day of every post.

Both lists are built from the searches alone and only then held against the record. They are two different orders and are checked apart.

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

## On the Air (PENDING, each run on the owner's word)

The names of the copy and of the trial folder were not checked from here. The branch goes into a folder of its own; `DATA_DIR` is **not** set to the copy's folder, or the copy counts as the
system's database and is refused.

```bash
cd ~/radar-trials/agent5-replay
uv run python -m research_prototypes.agent5_replay \
  --db ~/radar-trials/search-copy.sqlite \
  --record ~/radar-trials/agent5-coal.json \
  --practice-dir ~/radar-trials/search-practice \
  --out ~/radar-trials/agent5-replay-report
```
