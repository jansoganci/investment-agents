# Radar: a searchable news archive

2026-12-30 · Direction, design and test questions [approved](../DECISIONS.md). Step 1 is **merged**
and used by hand on the Air. The [practice questions](RADAR_SEARCH_TRIAL.md#practice-results-2026-12-30) of step 2 ran; the owner accepted the search as it is and froze it. The measuring questions did not run. No AI call.

**Radar's task:** for a subject, a name and a period, return the related posts of the archive completely and with little noise.
It does not explain, count money or name winners; that is Agent 5, which reads the **original posts** Radar found.

## Why not records

Radar v5 took every post apart into 20 fields when it arrived. After one improvement round 80.7% of the records were free of a critical
error (target 90%) and 56.9% of the important developments were covered (target 85%): [results](RADAR_V5_TRIAL.md). A wrong record stays in
the database; a post that is only filed and found keeps its text, and is read with the question in hand.

## What there is and what is missing

| Information | State |
|---|---|
| Original text, title, date, source | stored by Eye |
| Commodity, sector, region | the site's own tags, classified by Eye |
| Companies | listed companies a post is **about**, at most 6 |
| **Word search in title and text** | step 1: `find` |
| Institutions (Fed, a bank), subjects, themes | no label from Radar; found by their words |
| Search by meaning (embeddings) | not planned; step 3 decides |

## Step 1: search

- SQLite's own full-text search (FTS5) with its BM25 order: rare words weigh more, the title more than the text. No new
  dependency, no hand-kept list of weights, no AI cost per post.
- **Input:** one or more searches, an optional tag or company, from and to dates. **Output:** every match, best first: id, date, title,
  source, address, Eye's sentence, tags, the matching passage, and the **total number of matches**. If a list is cut, it says so.
- **Turkish:** endings are met by searching the stem (`kömür*`). Tried on 2026-12-30: FTS5 treats `ç ş ö ü ğ` well but not `ı`, so "altın"
  does not find "ALTIN". Index and question therefore pass through the same folding (`ı` → `i`).
- **Stems that change** (`stok` → `stoğu`, `çelik` → `çeliği`) are not found by `stok*`. No library and no stemmer for now: whoever writes the
  searches may add the second form (`stok* OR stoğ*`), and step 2 measures what the change costs.
- **From question to searches:** a sentence typed as it is finds little. Whoever asks (Agent 5 later, a person or an agent in the trial) writes 3 to 6 short
  searches with other words for the same thing; they are joined with OR into
  one query, so there is one BM25 order and each post is listed once.
- **"How many" and "which ones"** need every match read, not the best 20.
- Posts about one event are all listed; grouping them is not part of the first version.
- The index is built in memory when the archive is opened and is gone afterwards: no table, no upkeep, never out of date. A post of which only a part was readable is found and marked.
- The text stays on the machine that has the database. Nothing here goes to the cloud or to Decision Desk.

### Use

```bash
uv run python -m shared.radar find "bakir* AND (arz* OR uretim*)" --from 2026-11-01 --tag Bakır
```

- Several searches are written one after the other, before the options. `AND`, `OR` and `NOT` in capitals. An
  apostrophe or a hyphen inside a word is refused with a message; the stem does it (`cin*` instead of `Çin'in`).
- `--from`, `--to`: Istanbul days, both included. `--tag`: the site's tag or what Eye mapped it to (`copper`). `--company`: name or ticker.
- 20 posts are shown; `--limit N` or `--all` changes that. The total is always given.
- `--json` gives the same answer to a program, a wrong search included (`{"error": …}`, exit code 2). `cut` says that a limit left posts out, `text_status:
  "cut"` that only a part of a post was readable.

Several questions in one Python process open the archive once:

```python
archive = find.open_archive()            # shared/radar/find.py
archive.find(["bakir* AND arz*", "bakir* AND maden*"], since="2026-11-01")
archive.find(["platin*"])                # the same index
```

An archive is a snapshot: posts saved later are in the next one. Measured with 5,400 made-up posts of 500 words: opened in 1.8 s with 174 MB
of memory, each search about 0.06 s. At ten times as many posts a lasting index is worth another look.

Eye, Research, the private feed (`radar.v1`) and its translation do not change.

## Step 2: does it find the right posts?

**Twelve questions** that news alone can answer. The first four may be used to improve the searching; the other eight only measure.

| | Question | Period |
|---|---|---|
| practice | What reduced copper supply? | 2 weeks |
| practice | Why is coal output in China cut? | 2 months |
| practice | What was written about First Solar? | 2 months |
| practice | How did expectations about the Fed's rates change? | 2 weeks |
| 1 | How did oil stocks change? | 6 weeks |
| 2 | Which countries increase their gold reserves? | 2 months |
| 3 | For which raw materials do export restrictions grow? | 2 months |
| 4 | What is said about platinum's supply and demand? | 2 months |
| 5 | What does Goldman Sachs expect for copper, and did it change? | 2 months |
| 6 | Which commodity investments are postponed or cancelled? | 2 months |
| 7 | What happened around the Strait of Hormuz, and to oil shipping? | 1 month |
| 8 | Which mines closed or stopped? | 2 months |

**Related** means: the post helps to answer the question. Naming the same commodity is not enough.

| Rate | Right | Of | Target |
|---|---|---|---:|
| found | related posts the search returned | all related posts known | ≥ 90% |
| useful | related posts the search returned | all posts it returned | ≥ 50% |
| first ten (Precision@10) | related posts among the first 10 results | 10 | ≥ 80% |

The first two are the average over the eight questions, with every question shown beside it; a question without any related post is reported and
is in neither average. **First ten** has a target only for questions with at least 10 known related posts, and each of them must reach
it; for the others the number is shown without a target, because ten related posts do not exist.

**Which posts are known to be related?** Nobody reads 5,400 posts for this. For each question the candidates are collected in more
ways than the search itself: its results and those of the comparisons below, a wider search or a narrow tag, and 20 random posts of the period from the
rest. A question with more than 150 posts to read stops until the owner decides. A reader (Hermes) marks them without seeing which way brought
them. **"Found" is therefore an estimate**, never the real coverage of the archive; if the random posts hold related ones, the real rate is lower
and the target "found" is reported as INCONCLUSIVE, not as reached. The owner checks one random mark for each question and every one the reader was unsure about.

The searches of the eight questions are written down before any of their results is seen and are not changed afterwards. The trial runs on the Air, on
the owner's word, on a copy, read-only and without a paid call.

### Two comparisons in the same trial

Both are free and use the same questions and marks. The targets are judged on the plain search: title and text, with the searches as written, second forms included.

1. **Changed stems.** The same searches run once with the dictionary stem only and once with the second forms added. The difference in "found"
   and in "useful" is the effect. Each related post that is still missed gets its reason: changed stem, other words, or something
   else. Only if changed stems turn out to matter is a further solution discussed.
2. **What the order looks at.** An alternative, not part of step 1:

   | Order by | Holds |
   |---|---|
   | plain | title and text |
   | with tags | also the site's tags and the companies Eye found |
   | with tags and Eye's sentence | also Eye's one-sentence summary |

   All three rates are shown for each. Eye's sentence is **English** and the posts are Turkish, so it can mostly help with names and
   English words. An alternative replaces the plain search only if it is clearly better, and on the owner's word.

## Step 3: only if step 2 falls short

| What is missed | Then |
|---|---|
| posts whose words change their stem | a small solution of its own, chosen on what was measured |
| posts that say the same in other words | better searches first; after that, search by meaning |
| broad subjects bury the related posts | one to three subject labels per post, from the 15 categories of v5 |
| institutions | a label for whoever holds the view |
| the same event too many times | grouping |
| one figure is followed all the time | the official source of that figure, not the news |

One at a time, each measured on the same questions and approved on its own.

## Limits no search removes

- **The archive is short:** about 78 days and 5,400 posts on 2026-12-28. "The last five months" and "whose forecasts came true" cannot be answered yet.
- **Dragonomi is not read** (no membership; `eye.skip_sites`). Questions on Chinese shares, macro and geopolitics may stay weak. The trial
  counts what the archive has, not what it could have had.
- News do not show whether a price really moved, or what a company earns. Agent 5 needs prices, filings and macro data for that.

## Parked

`research_prototypes/radar_v5/`, `extract.v4` and `radar.v2` delivery stay in the repository, switched off, and are not developed further.
Nothing is deleted.
