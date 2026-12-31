# Agent 5: a question of mine, answered from the news

2026-12-30 · **First real question answered on the Air, from a copy** ([result](#first-real-trial-result-2026-12-30)). On a branch, not merged, not on the Air's `main`.
Why it is built this way: [literature](AGENT5_LITERATURE.md). Later ideas: [notebook](INTERPRETATION_AGENT_NOTES.md).

```bash
uv run python -m agents.interpretation "Çin'de kömür üretimi neden kesiliyor?" [--from DAY] [--to DAY] [--record FILE]
```

It runs only when I ask. Nothing schedules it and it never asks itself a question.

## The way of a question

| Step | Who | What |
|---|---|---|
| 1 | model | the period, and 4 to 8 searches in the words a news writer would use |
| 2 | code | drops words the archive does not have, runs the searches with Radar's `find` |
| 3 | model, code | a second round with new words from the posts found; then the searching stops |
| 4 | model | sorts at most 100 posts from title, first lines and matching passage: yes, maybe, no |
| 5 | model | picks at most 10 to read whole |
| 6 | model | claims, each with a word-for-word quote; which claims disagree |
| 7 | code | the quote is in the post, the numbers are in the quote, a forecast or opinion names a holder the post names |
| 8 | model, fresh question | does the text really say this? "Partly" is removed like "no" |
| 9 | model, separate question | do the claims that are left answer the question, what is missing, and the interpretation. It sees the checked claims only, never a post |
| 10 | code | each item has a basis and says what would prove it wrong; no new number, company or advice; both sides of a disagreement named |

The answer has three parts: what the news says, the interpretation, and what was not found, with the searches' period and counts. How many claims and items were removed is always told.
If the claims that are left do not answer the question, it says so and does not interpret; "no claim passed the checks" is told apart from "the news has no answer".
Posts that disagree are shown side by side; neither code nor model decides. If one side does not pass the checks, a warning names its post.

**Trends:** "rising" or "falling" is said only when a post itself compares, or the same measure is there for different dates. The number of posts and their dates are never a trend;
otherwise the answer says that comparable data is missing. Only the instructions carry this rule, code cannot check it.

## What it touches

- **Reads** `articles` and `tags` through `find`. It writes no table, not even a row in `runs`. `--record` writes one JSON file outside the repository, with quotes from posts: private. Its `trail` says for **every** post found how far it came:
  `over_the_limit`, `judged_unrelated`, `not_chosen_to_read`, `read_without_claim`, `claim_removed`, `claim_shown`. A post that is not there was not found by the searches.
- **Sends** the question and post texts to ChatGPT through the Codex CLI, without tools ([how it is closed off](RADAR_CODEX.md)). It uses Radar's model setting and its gate
  `radar.enrich.codex.usage_confirmed`; while that is `false`, nothing is asked. No other provider steps in.
- **Limits** in `settings.yaml`, `interpretation`. Code cannot see what share of the five-hour allowance is used; 100 short and 10 whole posts are meant to stay under 10%, which is an estimate.

## What code cannot see

A true quote with a wrong meaning (only step 8 looks at that, and it is a model), a post the searches missed, two posts copied from one agency report,
posts to read that crowd into one week (the model is told to spread them; the record shows their days), an
interpretation that leans to one side in its wording.

## First real trial, on the Air

Done once, for the coal question. Each step on my word. It uses a folder of its own and a **copy** of the database; the production folder and database are not touched. The limits 100 and 10 stay as they are.

1. I confirm that my ChatGPT plan allows this automated use, and that the texts of the posts go to OpenAI.
2. Find the copy and the folder of the search trial; their names were not checked from here. The reviewer remembers `search-copy.sqlite`, an older page says `copy.sqlite`. It is
   the right one only if it holds **5,593** posts; if not, stop and ask me.

   ```bash
   ls -l ~/radar-trials
   sqlite3 -readonly ~/radar-trials/search-copy.sqlite "select count(*) from articles"
   ```
3. The branch in its own folder, with the copy beside it, and `usage_confirmed: true` **only** in `~/radar-trials/agent5/settings.yaml`:

   ```bash
   git -C ~/Downloads/investment-agents fetch origin claude/sharp-johnson-laxz76
   git -C ~/Downloads/investment-agents worktree add --detach ~/radar-trials/agent5 FETCH_HEAD
   mkdir -p ~/radar-trials/agent5-data
   cp ~/radar-trials/search-copy.sqlite ~/radar-trials/agent5-data/investment-agents.sqlite
   ```
4. The period of the old trial, so that both are compared on the same days: `from` and `to` of `china_coal` in the trial folder's `results.json`.
5. One question, with the usage page and the clock read before and after:

   ```bash
   cd ~/radar-trials/agent5
   DATA_DIR=~/radar-trials/agent5-data uv run python -m agents.interpretation "Çin'de kömür üretimi neden kesiliyor, kesintiler artıyor mu?" --from FROM --to TO --record ~/radar-trials/agent5-coal.json
   ```
6. The old marks against the record: what became of the 32 related posts the old search found, and of the 16 it missed. No model is asked.

   ```bash
   uv run python - ~/radar-trials/search-practice ~/radar-trials/agent5-coal.json <<'EOF'
   import json, sys
   from collections import Counter
   from pathlib import Path
   from research_prototypes.radar_search import trial
   folder, trail = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())["trail"]
   results = json.loads((folder / "results.json").read_text())["results"]
   final = trial.owners_word(folder, trial.read_marks(folder, results)[0])[0]["china_coal"]
   related, old = {n for n, yes in final.items() if yes}, set(results["china_coal"]["ways"]["plain"])
   for name, posts in (("found before", related & old), ("missed before", related - old)):
       print(name, len(posts), dict(Counter(trail.get(str(n), {}).get("stage", "not_found") for n in posts)))
   EOF
   ```
   `not_found`, `over_the_limit` and `judged_unrelated` are losses. `not_chosen_to_read` is the limit of 10 and `read_without_claim` can be a second report of one event. The marks are
   Hermes's and provisional.
7. If the question stays under 10% of the allowance, the other three practice questions, on my word. The eight measuring questions stay closed.

I look at: is every claim true to its quote, is the interpretation only interpretation, is a trend claimed without a comparison, did it say when the news had no answer, do the ten posts
read crowd into one week.

## First real trial: result (2026-12-30)

Hermes's report from the Air; the record itself was not read here. Coal question, `gpt-6-sol` (medium), 10 calls, 44,397 tokens, 2 min 18 s. The share of the allowance was **not reported**.

| The 48 posts marked related in the search trial | Found then: 32 | Missed then: 16 |
|---|---:|---:|
| not found by the searches | 0 | 0 |
| over the limit of 100 | 2 | 11 |
| judged unrelated | 4 | 2 |
| judged related, not chosen to read | 18 | 2 |
| read, a claim shown | 7 | 1 |
| read, no claim | 1 | 0 |

- **Searching:** all 48 were among the 265 matches; 35 of them came into the 100 looked at. Sorting then lost 6 of those 35 (17%); whether the marks or the model are wrong is open.
- **News part:** 12 claims from 9 posts, none removed; their numbers agree with each other (56 + 8 = 64 mines). The days read are spread from 25 November to 29 December.
- **Weak:** no short answer on top; claims not in order of time; two statements left out what mattered in their own quote ("ekimden bu yana en yüksek", "mayıs sonunda"); the
  interpretation mostly repeats the news and hedges a cause the news states.
