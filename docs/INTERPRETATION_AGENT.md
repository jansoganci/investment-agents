# Agent 5: a question of mine, answered from the news

2026-12-30 · **Built and tested on made-up posts with a scripted model. No real model and no real post yet.** On a branch, not merged, not on the Air's `main`.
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
| 6 | model | claims, each with a word-for-word quote; which claims disagree; is the question answered at all? |
| 7 | code | the quote is in the post, the numbers are in the quote, a forecast or opinion names a holder the post names |
| 8 | model, fresh question | does the text really say this? "Partly" is removed like "no" |
| 9 | model, separate question | the interpretation. It sees the checked claims only, never a post |
| 10 | code | each item has a basis and says what would prove it wrong; no new number, company or advice; both sides of a disagreement named |

The answer has three parts: what the news says, the interpretation, and what was not found, with the searches' period and counts. How many claims and items were removed is always told.
If the posts do not answer the question, it says so and does not interpret. Posts that disagree are shown side by side; neither code nor model decides.

## What it touches

- **Reads** `articles` and `tags` through `find`. It writes no table, not even a row in `runs`. `--record` writes one JSON file outside the repository, with quotes from posts: private.
- **Sends** the question and post texts to ChatGPT through the Codex CLI, without tools ([how it is closed off](RADAR_CODEX.md)). It uses Radar's model setting and its gate
  `radar.enrich.codex.usage_confirmed`; while that is `false`, nothing is asked. No other provider steps in.
- **Limits** in `settings.yaml`, `interpretation`. Code cannot see what share of the five-hour allowance is used; 100 short and 10 whole posts are meant to stay under 10%, which is an estimate.

## What code cannot see

A true quote with a wrong meaning (only step 8 looks at that, and it is a model), a post the searches missed, two posts copied from one agency report, an
interpretation that leans to one side in its wording.

## First real trial, on the Air

Not done. Each step on my word. It uses a folder of its own and a **copy** of the database; the production folder and database are not touched.

1. I confirm that my ChatGPT plan allows this automated use.
2. The branch in its own folder, with the copy of the search trial beside it, so that its 26 misses can be compared:

   ```bash
   git -C ~/Downloads/investment-agents fetch origin claude/sharp-johnson-laxz76
   git -C ~/Downloads/investment-agents worktree add --detach ~/radar-trials/agent5 FETCH_HEAD
   mkdir -p ~/radar-trials/agent5-data
   cp ~/radar-trials/copy.sqlite ~/radar-trials/agent5-data/investment-agents.sqlite
   ```
3. In `~/radar-trials/agent5/settings.yaml` only: `usage_confirmed: true`.
4. One question first, with the usage page read before and after:

   ```bash
   cd ~/radar-trials/agent5
   DATA_DIR=~/radar-trials/agent5-data uv run python -m agents.interpretation "Çin'de kömür üretimi neden kesiliyor, kesintiler artıyor mu?" --record ~/radar-trials/agent5-coal.json
   ```
5. If it stays under 10%, the other three practice questions. The eight measuring questions stay closed.

I look at: is every claim true to its quote, is the interpretation only interpretation, did it say when the news had no answer, and how many of the 26 posts missed in the search trial came back.
