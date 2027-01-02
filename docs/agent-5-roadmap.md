# Agent 5: roadmap

2027-01-02 · **Architecture, the nine packages and the targets: accepted by the owner. Nothing is built or run.** Each package still starts only on the owner's word
([decisions](#decisions)).

**Since then (2027-01-02):** package 1 passed on the Air ([result](AGENT5_REPLAY.md#result-on-the-air-2027-01-02)). Package 2 ran there and no order passed
([result](AGENT5_ORDER.md#result-on-the-air-2027-01-02)), so the condition of package 7 is met. The owner puts **package 7 before packages 3 and 4**; its first part, [7a](AGENT5_RERANKER.md), is merged and
audited; the second, [7b-1](AGENT5_RERANKER_RUNTIME.md), is code for the real models, tested with stand-ins only. No model was downloaded or run. The text below is the accepted plan, unchanged.

## Decision in short

- **Keep the present design** and measure first. Then change one thing at a time, and keep a change only when its own measurement passes.
- **No embeddings, no vector database and no new ranking rule now.** Each has a condition below that must be met first.
- **First work: package 1**, an offline replay of the coal question. It asks no model and changes nothing in Agent 5 or Radar.
- It runs on the Air (M2, 16 GB), on the existing database **copy**. New work branches from the Agent 5 branch, which is not merged into `main` yet.

**Versions read**

| What | Version | State |
|---|---|---|
| Repository | `main`, `06e1343` | Agent 5 is **not** in it |
| Agent 5: `ask.py`, `prompts.py`, `render.py`, its settings and design page | `0470d76` (branch `claude/sharp-johnson-laxz76`), read with `git show` | written, tested on made-up posts, one real question; no pull request |
| `shared/radar/find.py`, `shared/radar/checks.py` | the same in both versions | merged; the search is frozen |
| The coal record, the database copy, the 310 marks | **not verified**: on the Air, not opened | known only from the written report |

Each statement is one of three kinds: **code** (seen in the versions above), **measured** (an earlier trial, as reported) and **proposal** (everything in the packages; the owner accepted the plan, not its results).

## Who does what

| Part | Task | In this roadmap |
|---|---|---|
| Eye | collects posts, keeps the original text | unchanged |
| Radar | finds posts (`find`) | **frozen**, unchanged |
| Agent 5 | answers when asked, with sources; its interpretation is separate | the only part that may change |
| Decision Desk | shows | unchanged |

Kept throughout: the original text, SQLite as the source of truth, the `radar.v1` contract, and the code checks of quotes, numbers and holders. Radar v5
stays parked and `radar.v2` sending stays off.

## What is known

### Measured: the coal question, 2026-12-30

Hermes's report from the Air; the marks are provisional. **One question: nothing here may be generalised.**

| The 48 posts marked related | Number |
|---|---:|
| among the 265 candidates | 48 |
| over the limit of 100 | 13 |
| in the first 100 | **35** |
| … judged unrelated | 6 |
| … judged related, not read | 20 |
| … read | 9 |
| … read, a claim shown | 8 |

10 model calls, 44,397 tokens, 138 seconds. The share of the five-hour allowance was not reported.

- The 48 are the related posts **somebody read**, not all that exist. Most of the 265 candidates may have no mark; they count as unknown, never as unrelated.
- **How many different developments the 20 unread posts tell is not known.** They may be 20 losses or mostly repeats.
- The answer had 12 claims from 9 posts. 8 of those posts are among the 48, so one is not.

### Code: what matters for the packages

| Fact | Where (`0470d76`) |
|---|---|
| The first 100 are taken in turn, one post from each search. With L searches, the first 100 ÷ L of every list are always in | `ask.py`, `best` (line 153) |
| So each of the 13 lost posts stood below that depth **in every search that found it** | follows from `best` |
| A post found by several searches keeps one passage: that of the list it is met in first | `ask.py`, line 158 |
| Sorting sees the title, the first 300 characters and, when it is not already in them, that one passage of about 30 words | `ask.py`, `short`; `find.py`, `PASSAGE_WORDS` |
| A post over 8,000 characters is read as its first 8,000, or, when that one passage stands further on, as its first 4,000 and 4,000 around the passage | `ask.py`, `shortened` |
| The record keeps the searches with their round, the candidates in the order found, the first 100 in order, and tokens for each call | `Result`: `searches`, `trail`, `sifted`, `calls` |
| It does **not** keep ranks, scores or the passage shown. They come back only by running the same searches on the same copy | `Result` |

### The three limits

| Limit | What it does | Judgement (proposal) |
|---|---|---|
| 100 in short | cost 13 of 48 posts in the coal question | keep; test the order first (package 2), because a higher limit costs tokens in every question |
| 10 read whole | left 20 related posts unread | keep; whether that lost information is known only after package 4 |
| 12 claims | the coal answer had exactly 12, so it **may** have been full | keep; reading more posts alone may add nothing. With one claim for each development, 90% coverage cannot be reached above 13 developments |

The design page keeps 100 and 10 for the trial. Changing any of the three is the owner's decision, not a result of this roadmap.

## Contradictions found

1. **Which work is next.** `STATUS.md` on `main` names the scheduled news sync. The Agent 5 branch names the short answer and the interpretation (package 6). **Settled by the owner:** the
   replay comes first. `STATUS.md` does not say so yet.
2. **Agent 5's state.** `PRODUCT.md` on `main` says "planned, not built"; the branch has a written first version.
3. **Package 3 needs package 4.** Whether the evidence was visible can only be counted once the evidence sentences are marked.
4. **Package 3 against the token target.** A second passage of 30 words is roughly 65–75 tokens (estimate). For 100 posts that is 6,500–7,500 in sorting alone, while
   +10% allows about 4,400. It fits only if the second passage is shown for some posts, or if tokens are saved elsewhere.
5. **Package 8 cannot start from the coal question:** all 48 were among the candidates. Its condition can only appear in 9a, the practice part of package 9, so it
   stands between 9a and 9b and not before package 9.
6. **The sealed questions are not secret.** Their searches are fixed, but the wording of the questions stands in a repository document. They are unused, not unseen.
7. **The token target cannot be measured on the sealed questions.** It compares a question with its own earlier run, and a sealed question runs only once.

## Order of work

| Order | Package | Waits for | Model calls |
|---|---|---|---|
| 1 | [1 Replay](#1-offline-replay) | the owner's word to start | 0 |
| 2 | [2 Order](#2-order-of-the-candidates) | 1 | 0 |
| 3 | [4 Labels](#4-developments-and-evidence): 5 posts first, then the rest | 1 | none by Agent 5; Hermes reads over the subscription |
| 4 | [3 Passages](#3-one-passage-or-two) | 1, 4 | 0 to measure |
| 5 | [5 Choice](#5-choosing-the-ten-posts) | 1, 4 | 0 to choose; a few posts to label |
| any time | [6 Answer](#6-the-shape-of-the-answer) | nothing | 0, then a few |
| only if needed | [7 Local reranker](#7-local-reranker) | 2 failed | 0 external |
| then | [9a Practice](#9-practice-then-the-sealed-questions) | the packages kept | yes |
| only if needed | [8 Hybrid search](#8-hybrid-search) | a miss through other words, seen in 9a | 0 external |
| only if 8 is applied | 9a again | 8 | yes |
| last, once | 9b Sealed questions | 9a passed with the final setting | yes |

```text
9a practice ─┬─ no miss through other words ──────────────────────────────┬─ 9b, once
             └─ such a miss → 8 ─┬─ not applied: BM25 stays ───────────────┤
                                 └─ applied → 9a again, with the new setting ┘
```

**Rules for all packages**

- One variable at a time; everything else stays as in the coal record. Settings are written down before the result is seen.
- A change that passes is a candidate. It enters Agent 5 only on the owner's word, on a branch, with its tests.
- The Air and its database copy are the agreed place. Each run there, new model use and a model download still need an approval of their own.
- A result is **PASS**, **FAIL** or **NOT MEASURABLE**. The last is never counted as a pass.
- Post texts, records and labels stay outside the repository.

## The packages

### 1. Offline replay

- **Purpose:** reproduce the coal run exactly, so that later comparisons can be trusted, and learn why 13 posts were lost.
- **Depends on:** the coal record, the same database copy (5,593 posts), both on the Air.
- **Input held fixed:** copy, period and the recorded searches of both rounds (PLAN and MORE). Nothing is asked again.
- **Output:** a small prototype outside the running system, and a report without post texts.
- **Measures:** for each of the 13 lost posts, its rank in every search and the number of searches that found it; candidates and related posts that only the second
  round brought; input and output tokens for each kind of call.
- **Pass:** the same 265 ids in the same order as `trail`, and the same first 100 in the same order as `sifted`.
- **Stop:** any difference. The cause is reported and no later package uses the replay.
- **Cost:** 0 model calls. No new dependency.
- **Way back:** delete the prototype; nothing else knows it.

### 2. Order of the candidates

- **Purpose:** find out whether another order brings more related posts into the first 100.
- **Depends on:** package 1 passed.
- **Variable:** only the order of the same 265 candidates:

  | | Order |
  |---|---|
  | a | in turn, as today |
  | b | all searches joined with OR, one BM25 list |
  | c | RRF, k = 60 |
  | d | the first 5 of every search kept, the rest by RRF, k = 60 |

  k and 5 are not tuned. Equal scores: newest first, as in `find`.
- **Known risk of c:** first place in one search scores 1/61; place 61 in two searches scores 2/121, which is more. A post found by one unusual search can fall out.
- **Output:** one table, and the ids gained and lost against a.
- **Measures:** related posts in the first 100; the same for posts found by **one** search only; gained and lost separately, not only the sum; unmarked posts that come in.
- **Pass:** the coal development target, at least 44 of 48, and no related post found by a single search is lost against a. If several pass, the simplest is the candidate.
- **Stop:** none passes: today's order stays and the condition of package 7 is met.
- **Cost:** 0 model calls.
- **Way back:** today's order was never changed.

### 3. One passage or two

- **Purpose:** separate "the evidence was never shown" from "the model saw it and said no".
- **Depends on:** package 1; the evidence sentences of package 4.
- **Variable:** the passage shown. Today's one, against two: today's and, from the best-ranked other search, the first that neither overlaps it nor stands in the first 300
  characters. `find.py` is not touched: every search already returns its own passage.
- **Output:** for every related post: not shown · shown and judged unrelated · shown, not read · read without a claim · claim shown.
- **Measures:** evidence visibility for sorting and, apart from it, for reading (the cut at 8,000 characters); how many posts have a second passage at all; added characters. The 6 posts
  judged unrelated are looked at one by one.
- **Pass:** visibility of at least 95% and a token estimate within +10% of the coal question's own 44,397.
- **Stop:** one passage already reaches 95%, or the second adds nothing: today's stays.
- **Cost:** 0 model calls to measure. Whether the model then judges better needs new calls and belongs to package 9.
- **Way back:** today's passage stays the default.

### 4. Developments and evidence

- **Purpose:** count information instead of posts.
- **Depends on:** the 48 marked posts. The reader is not told how far each post came.
- **Variable:** none; this makes the yardstick.
- **Output:** one file outside the repository with, for each post: the development it tells (several are possible), the evidence sentence word for word, its kind (`fact`, `forecast`,
  `opinion`), and its relation to the others: new, repeat, update, changed forecast, contradiction.
- **Rules:** no post is deleted or merged. Different amounts, units, directions, periods, or planned against done are never a repeat. A post without a label is **unknown**, not unrelated.
- **Measures:** different developments in the 48, in the first 100, in the 10 read and in the claims; **what the 20 unread posts add**; pairs that contradict each other.
- **Pass:** 48 of 48 labelled, every evidence sentence found in its post by code, and the owner agrees with at least 4 of 5 random ones and has settled every unsure one.
- **Stop:** less agreement: the definitions are corrected once and all 48 are labelled again. If that fails too, packages 3 and 5 wait.
- **Pilot first, 5 posts:** chosen by length, the longest and the shortest among them. The usage page is read before and after, with nothing else running. Report: allowance
  used, time, and tokens if they are shown.
- **After the pilot, stop.** The real use for 5 posts and what it means for the other 43 go to the owner, who decides. If the use cannot be read, it is NOT MEASURABLE and
  the 43 do not start. The 5 labels are kept if the definitions did not change.
- **Cost:** not known before the pilot. The rough 11% of a five-hour allowance for 48 posts (scaled from 310 marks at 71%, other use included) is **not a budget promise**.
  This is model use and needs approval, for the pilot and again for the rest.
- **Who:** Hermes labels, the owner checks the sample.
- **Way back:** the labels are a file of their own; the old marks stay as they are.

### 5. Choosing the ten posts

- **Purpose:** see whether code can choose the 10 posts as well as the model call PICK.
- **Depends on:** packages 1 and 4.
- **What PICK receives (code, `ask.py`, `_choose`):** **every** post of the first 100 that sorting did not mark "no": "yes", "maybe" and "unanswered", whether it has a label of ours or not. It is
  asked only when there are more than 10. Code then drops numbers that are not in the set, fills empty places in the order "yes" first, and cuts at 10.
- **What the 29 is:** the posts **marked related beforehand** that passed sorting (20 not read + 9 read). It is a part of PICK's set, **not its size**. The size is not in the coal report; it is counted
  from `sifted` in the record, without a model. It is at least 30: ten posts were read and only 9 of them are among the 48.
- **Variable:** who chooses. Both choose from that same real set, with the same recorded verdicts and the same limit of 10. PICK's choice is the recorded `read`; PICK is not asked again.
- **Code's rule, fixed beforehand:** "yes" before the rest, then today's order; a post that only repeats a chosen one waits. Different numbers, units, directions, dates or status are
  never a repeat. The labels of package 4 judge the result and are **not** given to the code.
- **Posts without a label are unknown, not unrelated.** Those that either method chose are read and labelled once, without saying which method chose them, before the two are compared. A
  development found this way counts for both. What stays unlabelled in the set is reported as a number.
- **Limit of the test:** verdicts exist only for the 100 posts of the coal run. It cannot be combined with a new order from package 2 without new calls.
- **Output:** the size of the real set and how much of it is labelled; both choices side by side, with the developments each one covers.
- **Measures:** coverage of the **known** developments in the set; contradictions with both sides chosen; tokens of the PICK call that would be saved.
- **Pass:** coverage of at least 90% and not below PICK's, and every known contradiction with both sides.
- **Stop:** otherwise PICK stays. If a chosen post stays unlabelled, the comparison is NOT MEASURABLE and PICK stays. If PICK itself is below 90%, that is reported as a finding about the limit of 10.
- **Cost:** 0 model calls to choose; labelling the unlabelled chosen posts, at the cost measured in the pilot of package 4.
- **Way back:** PICK is not removed until the owner says so.

### 6. The shape of the answer

- **Purpose:** an answer that can be read quickly and checked easily. The first trial named the gaps: no short answer on top, claims not in order of time, two statements that left out
  what mattered in their quote, an interpretation that repeats the news.
- **Depends on:** nothing above; it can be done at any time.
- **Already there (code):** source, day and link for each claim, the quote, a separate interpretation, a part for what is missing.
- **Variables, one after the other:**
  1. Order of time and layout: code only, tried on the recorded claims.
  2. A short answer on top, written from the checked claims only, each sentence with its claim numbers.
  3. Statements that keep what matters in their quote.
- **Rule that stays:** the number of posts or claims never shows a trend in production. "Artıyor mu?" needs the same measure for different dates; without it the answer says that the
  evidence is missing.
- **Output:** the same answer before and after, side by side.
- **Measures:** unsupported statements, the short answer included; claims with a date, source and quote; missing evidence named; the owner's judgement.
- **Pass:** 0 unsupported statements, every claim dated and sourced, and the owner prefers the new form.
- **Stop:** one unsupported sentence in the short answer: that step is withdrawn.
- **Cost:** step 1: 0 calls. Step 2: about 1 call for each try, step 3: about 2, on recorded input; each needs approval.
- **Way back:** each step is a commit of its own on a branch.

### 7. Local reranker

- **Condition:** no order passes package 2.
- **Purpose:** let a small local model order the 265 candidates. It only orders; it never decides that a post is unrelated.
- **Depends on:** packages 1 and 2; approval for the download and for the M2 with 16 GB, which is the Air.
- **Variable:** the order. Each model alone against today's order: `modernbert-tr-reranker`, then `bge-reranker-v2-m3`.
- **Output:** the table of package 2 with two more rows, and the machine figures.
- **Measures:** related posts in the first 100; time cold and warm for all 265; peak memory; swap before and after.
- **Pass:** the same rule as package 2 (the coal development target of 44 of 48, no related post found by a single search lost); suggested for the machine: at most 60 seconds, at most 2 GB, no growth of swap.
- **Stop:** swap grows, a scheduled job is disturbed, or neither model passes. No third model is tried without a new decision.
- **Cost:** 0 external calls; a download, disk space and an environment of its own. The project's dependencies do not change.
- **Way back:** delete that environment and the model files.

### 8. Hybrid search

- **Place:** after 9a and before 9b. It is skipped when 9a does not show the condition.
- **Condition:** related posts are missing from the **candidates** because they use other words. In the coal question that was 0 of 48, so the condition is **not met today**.
- **Purpose:** find posts that say the same in other words.
- **Depends on:** the first round of 9a, with each miss and its reason documented; approval for the download. It does **not** wait for 9b.
- **Variable:** the source of candidates: BM25 alone against BM25 with one embedding model. Candidates: `BGE-M3`, `Turkish-E5-large`, one at a time.
- **Output:** posts gained and lost for each question, never only an average.
- **Measures:** related posts among the candidates; unrelated ones added; time and memory as in package 7.
- **Pass (suggested):** at least half of the documented misses are found, and no related post BM25 had found is lost from the first 100.
- **Stop:** otherwise BM25 stays alone, and the results of 9a stand.
- **If it is applied:** 9a runs again with the new setting. Only then may 9b start.
- **Cost:** 0 external calls; download, and vectors for the posts. **No vector database for now:** one file that can be made again, outside SQLite and its backup.
- **Way back:** delete the file and the models. Radar's search was not changed.

### 9. Practice, then the sealed questions

- **Purpose:** first improve on known questions, then measure once on unused ones.
- **Depends on:** the packages that were kept; an approval for each part. Package 8 is not needed to start 9a.
- **9a, practice:** the four practice questions and 2–3 questions **without** an answer in the archive, which still have to be written. Changes are allowed here, one at a time.
  1. **Own starting point:** each question runs once with Agent 5 as it is at `0470d76`, same copy and period. Coal has it already (44,397 tokens); the others do not.
  2. The same questions with the changes that were kept.
  3. Every related post missing from the candidates is listed with its reason. Misses through other words open [package 8](#8-hybrid-search).
  4. If package 8 is applied, step 2 is repeated in full with the new setting.
- **9b, sealed:** the eight sealed questions, last, with **one** fixed setting, **once**: the acceptance test. Commit, model and limits are written down before. Nothing is tuned afterwards;
  another measurement needs new questions.
- **Output:** one table with every question on its own and a **separate** one with the averages; coal is always named as a question used for improving.
- **Measures:** all [targets](#targets); for questions without an answer, how often Agent 5 says so.
- **Pass:** 9a: the general targets, and "no answer" said every time it is true. 9b: the same targets, unchanged. A target that cannot be measured is named and not counted as passed.
- **Stop:** 9a does not pass: 9b is not started. A fault during 9b is reported; the run is not repeated to get a better result.
- **Cost (estimate, at the coal question's 44,397 tokens):** starting points of three practice questions about 133,000 tokens; each round of the four about 178,000; the questions without an
  answer on top, twice; the eight sealed ones about 355,000. Reading and marking posts comes on top and cost more than the answers in the search trial.
- **Way back:** Agent 5 stays on its branch until the owner approves a merge.

## Targets

Accepted by the owner on 2027-01-02, with these corrections.

**Coal development target, packages 2 and 7 only:** at least **44 of the 48** known related posts in the first 100 (today 35 of 48, 72.9%). It helps to choose between orders. It is not a general
target and no proof of success: the question was used for improving.

**General targets, for 9a and 9b:**

| Target | Counted | Of | Coal today | Target |
|---|---|---|---|---|
| Recall@100 | known related posts in the first 100 | all known related posts of the question | 72.9% (35 of 48) | ≥ 90% |
| Evidence visibility | related posts whose evidence sentence stands whole in the text shown | related posts in the first 100 with a labelled sentence | NOT MEASURABLE | ≥ 95% |
| Development coverage | different known developments with at least one claim shown (package 5: one post chosen) | different known developments in the related posts of the question (package 5: in PICK's real set) | NOT MEASURABLE | ≥ 90% |
| Unsupported claims | statements their post does not fully support, by a person's check | every statement shown, short answer included | NOT MEASURABLE: the model's check removed none of 12 | 0 |
| Contradictions kept | known contradictions with both sides shown (package 5: chosen) | known contradictions with both sides among the candidates (package 5: in PICK's real set) | NOT MEASURABLE | 100% |
| Tokens | tokens of the question after the change | tokens of the **same question** with Agent 5 unchanged, same copy and period | starting point: 44,397 | ≤ +10% (coal: 48,836) |

**How results are read**

- **PASS, FAIL or NOT MEASURABLE**, for each target and question. Without labels, a starting point or anything to divide by, it is NOT MEASURABLE: never 0%, never 100%, never a pass.
- **Questions and averages are shown apart.** An average takes only the measurable questions and says how many ("3 of 4"). A question below the target is named even when the average passes.
- **Nothing passes as a whole while a target is NOT MEASURABLE.** The result then names what is missing, and the owner decides.
- **Tokens:** coal's 44,397 is never used for another question. The sealed questions have no starting point, so this target is NOT MEASURABLE in 9b; their tokens are reported as they are.
- **Questions without an answer** have no related posts: Recall@100, visibility and coverage are NOT MEASURABLE there. What counts is that Agent 5 says so.
- **Small numbers:** First Solar has one known related post, so its rate can only be 0% or 100%.
- **Recall@100 counts known posts only.** New related posts found on the way are added for every version compared.

**Radar's targets are separate** and belong to the frozen search: found ≥ 90%, useful ≥ 50%, first ten ≥ 80%. The practice run gave 86.8% (estimate), 84.7% and 93.3%. The owner
accepted the search without a passed test. No result here changes those figures.

## Future Extensions

Ideas to look at later. They are **not part of the nine packages**, not approved and not planned; each would need a decision of its own.

- **Weekly news digest:** what mattered in the week, by development and not by post.
- **Emerging theme detection:** topics that appear more often than in the weeks before.
- **Event evolution and timeline tracking:** how one development goes on over weeks: update, correction, reversal.
- **Natural-language search through Decision Desk:** asking there instead of on the command line.
- **Integration with price, macroeconomic and company data:** for questions the news alone cannot answer, such as "artıyor mu?".

## Decisions

**Made by the owner, 2027-01-02**

| Question | Decision |
|---|---|
| Design and packages | accepted, with the corrections in this version |
| First work | package 1 |
| Where trials run | on the M2 Air, on the existing database copy |
| Branch | new work starts from the Agent 5 branch |
| Agent 5 in `main` | not merged yet |
| Labels | Hermes labels, the owner checks the sample |
| Targets | accepted as in [Targets](#targets) |

**Still open, not needed for package 1**

1. **What decides a general target**, the average or every question? Suggested: the average for Recall@100, visibility and coverage; every question for unsupported claims, contradictions and tokens.
2. **Tokens in 9b:** suggested: reported only, and left out of the acceptance test, because they cannot be measured there.

These decisions stand only here so far: `STATUS.md` and `DECISIONS.md` are unchanged.
