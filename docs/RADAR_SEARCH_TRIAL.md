# Radar search: the trial

2026-12-30 · Tool **merged**; **no trial has run**. What is measured and the targets: [design, step 2](RADAR_SEARCH.md#step-2-does-it-find-the-right-posts).

## What was fixed beforehand

The twelve questions, their searches and the wider searches are in [questions.json](../research_prototypes/radar_search/questions.json), written without
seeing the archive or any result (their author knew ten of its posts from the Radar v5 trials). The code refuses to run the eight **measuring** questions if anything in them changed. The four **practice** questions may be
changed after their report; what is learnt from them must not change the other eight.

**First start (2026-12-30):** `prepare` stopped before writing anything, as intended. Copper would have needed 288 posts and the Fed 362 (coal 109, First Solar 32). The owner
decided to shorten these two practice questions from two months to two weeks. Their searches and the eight measuring questions are unchanged.

## What the reader gets

For each question, at most 150 posts in random order, without saying why a post is there:

- what the search returned, and what its three comparisons returned (dictionary stem only; with tags; with tags and Eye's sentence),
- what a wider search or a tag brings,
- 20 random posts of the period that none of these reached.

If a question needs more than 150, **nothing is written** and the table of counts goes to the owner. `--accept ID` then reads all of them; none is dropped silently.

## How sure the result is

- **"Found" is an estimate.** It counts only related posts that somebody read. The whole archive is never read, so its real coverage is not known.
- No related post among the 20 random ones does **not** mean that nothing was missed: up to about 14% of the unread posts could still be related.
- If one of them is related, the target "found" of that question is **INCONCLUSIVE**, however high the rate is, and so is the average over all questions. Example:
  20 of 21 known posts found is 95.2%, but one related post among 20 drawn from 1,000 unread ones projects to 28.6%. Both numbers are shown; with 20 posts the
  second is rough. A rate below the target stays "NOT reached", because unread posts can only lower it. If every post of the period was read, nothing is open and the
  rate counts.
- One random mark for each question shows a careless reader, not a correct one. The report says how many agreed.
- "Useful" and "first ten" have no such gap: every post the search returned was read.

## Commands

On the Air, after the pull request is merged and the folder updated, each step on the owner's word. No step calls a model or sends anything; only the reading is done by Hermes.

**Before:** Hermes confirms which model it reads with, through which account, and that this costs nothing extra. It writes that into `reader` of each file in `marks/`.

Practice first, from a **copy** of the database such as last night's backup. The system's own database is refused:

```bash
uv run python -m research_prototypes.radar_search prepare ~/radar-trials/search-practice --group practice --db ~/radar-trials/copy.sqlite
```

Hermes reads `to_read/`, and fills `marks/`: `related`, `why`, `unsure` for every post. It does not open `results.json` before that. Then the owner's part:

```bash
uv run python -m research_prototypes.radar_search check ~/radar-trials/search-practice
```

The owner reads `owner.md` (one random post for each question without Hermes's answer, and every unsure one with it) and answers in `owner.json`. The owner's word counts.

```bash
uv run python -m research_prototypes.radar_search report ~/radar-trials/search-practice
```

`report.txt` holds the rates and comparisons; `missed.json` lists the related posts the search did not return. Hermes adds a `reason` to each (`changed_stem`, `other_words`,
`something_else`) and the report is made again.

The eight measuring questions are a separate start, later:

```bash
uv run python -m research_prototypes.radar_search prepare ~/radar-trials/search-measure --group measure --db ~/radar-trials/copy.sqlite
```

The folder holds whole posts: outside the repository, never in git.
