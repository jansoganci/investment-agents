# Agent 5: what the literature says about answering a question from the news

2026-12-30 · **Research only. Nothing here is designed, approved or built.** Agent 5's first job, as the owner sees it: turn a question into a few
searches, read the posts, answer with sources, then add its own interpretation in a separate, labelled part.

**How it was read.** Papers were opened as full PDFs; I read the abstract, method, main results and limits, not every appendix. The three Anthropic pages were read through a fetching tool, one of them partly as
its summary. What could not be opened is listed
at the [end](#not-opened). "Strength" is my judgement. Nearly all experiments use English text. Examples come only from the four practice questions.

## 1. From a question to searches, and when to stop

| Source | What it says | Strength | Fits us? |
|---|---|---|---|
| [SIRA](https://arxiv.org/abs/2605.06647), Meta, 2026 | A model first writes the words a **relevant document would use**, drops those the archive does not contain or that are everywhere, then runs one BM25 search. Recall@10 0.69 against 0.53 for plain BM25. Expansion without that check stayed at BM25's level or below (0.53, 0.48) | Medium: ten datasets, but a preprint by its makers; it also enriched the documents, so the gain is not from the query alone | **Yes.** It is our gap: "fell", "paused production". `find` already returns the total for a word, so the check is free |
| [Boolean queries by LLMs](https://arxiv.org/abs/2505.07155), 2025 | Ten models: recall well below expert queries, large differences between models and prompts. Broken queries must be caught. Searches built **from known relevant documents** and joined with OR came close to expert recall (best 0.74, experts 0.72), at much lower precision | Good: repeats two earlier studies; medical literature | **Yes:** take new words from the first good posts, search again |
| [MADQA](https://arxiv.org/abs/2603.12180), Snowflake, 2026 | After a failed search, good agents change the query a lot; weak ones rephrase it slightly and loop. People stop wasting effort sooner | Medium: 2,250 questions, PDFs | Yes, as a rule for the second round |
| [Cited but Not Verified](https://arxiv.org/abs/2605.06635), PwC, 2026 | From 2 to 150 tool calls, citations that hold fell from 79% to 17% in one model and from 80% to 58% in another | Medium: preprint, a model as judge, open web | Yes: more searching is not safer |
| [Stopping rules](https://arxiv.org/abs/2106.09871), 2021 | Simple rules such as "stop after some batches with little new" miss the wanted recall by widely varying amounts | Good: 450 runs, but classification, not search | Yes, as a warning |

**For us.** Round 1: 4 to 8 searches in the words a news writer would use (for copper supply: "üretimi durdurdu", "maden kazası", "sevkiyat düştü", not only
"arz azaldı"). Words with zero or far too many matches are dropped by code. Round 2: new words **taken from the posts found**, not synonyms of the question. Then stop.
No source gives a reliable sign that everything was found: the answer states its searches, period and counts and never says "all".

## 2. Sifting hundreds of results cheaply

| Source | What it says | Strength | Fits us? |
|---|---|---|---|
| [Summaries for relevance](https://arxiv.org/abs/2512.05334), 2025 | Judging from an 80-token summary agreed with people as well as judging from the full text (GPT-4o); a small model became unstable | Good for "is it related"; documents were short, about 360 tokens | Yes, for sorting, not for answering |
| [Less is Less](https://arxiv.org/abs/2201.08721), Microsoft, 2022 | Judging from title and matching passage or with the full text too: the full text helped mostly for **long, rare and question-type** queries | Medium: 12,000 real pairs, older model | Yes, and a warning: ours are questions |
| [Batched judging](https://arxiv.org/abs/2505.12570), 2025 | Several passages in one call are competitive with one by one, and faster; repeating in shuffled order helps | Good: three datasets, three models | Yes: batches of about 20 |
| [Threshold priming](https://arxiv.org/abs/2409.16022), 2024 | In a batch, strong early documents lower the scores of later ones | Medium: ten topics, older models | Yes: shuffle, ask yes / maybe / no, not a score |

**What should the first pass read?** No source compares these for Turkish news. All are already stored:

| Option | For | Against |
|---|---|---|
| Eye's sentence | short, neutral, one per post | English; one sentence can drop the detail asked for, and a bulletin has many subjects. In the trial it made the *search* worse (useful 68.1%), which says nothing yet about sifting |
| Title and first lines | Turkish; news usually opens with the main fact (convention, not a finding I could verify) | a fact in paragraph six or in a bulletin is lost |
| Title and matching passage | Turkish; shows **why** the post was found, also deep in a bulletin; `find` returns it (30 words) | a passage can mislead without its context; missing if only the title matched |

**My recommendation to test first: title + matching passage + first two sentences**, Eye's sentence as the comparison. "Maybe" counts as yes. Whole posts are then read for
about 10 to 15. This can be measured **on the 310 marks we already have**.

### What one question would cost

My estimate, not a measurement: 150 posts sifted at 200 tokens, 15 read whole at 1,500, plus searching, answering and checking: about 74,000 tokens in, 12,500 out.

| | Cheap API (list price in `settings.yaml`, peak, 2026-10-09) | ChatGPT subscription |
|---|---|---|
| One question as above | Flash about $0.04, Pro about $0.15 | about 11% of a five-hour allowance |
| Reading all 150 whole | Flash about $0.09, Pro about $0.37 | about 34% |
| What breaks the limit | thinking: with Pro, about 26,000 thinking tokens already reach $0.25 | reading whole posts |

The subscription column scales the practice run (71% for 310 marks, other use included) by tokens, so it is rough. **Both ways fit $0.25 if whole posts stay near 15.** For a smaller share of the allowance: 100 sifted and 10 read is about 8%.

## 3. Tying every claim to its source, and catching inventions

| Source | What it says | Strength | Fits us? |
|---|---|---|---|
| [Verifiability of answer engines](https://arxiv.org/abs/2304.09848), Stanford, 2023 | In four live products 51.5% of sentences were fully supported and 74.5% of citations supported their sentence | Good: human judges; old products. The 2026 PwC study above still finds 39 to 77% for leading models | Yes: a link proves nothing by itself |
| [Attribute First, then Generate](https://arxiv.org/abs/2403.17104), 2024 | Choose the exact passages first, write only from them. Checking time fell from 47 to 22 and from 59 to 35 seconds; support rose in one task (88 to 94%) and fell in the other (89 to 80%) | Medium: small human test | **Yes:** short quotes make the owner's check quick |
| [Correctness is not Faithfulness](https://arxiv.org/abs/2412.18004), 2024 | A model may answer from memory and look for a citation afterwards: up to 57% in a planted-text test | Low to medium: one model, one experiment | Yes: a reason to fix the quotes **before** writing |
| [Anthropic's guide](https://platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/reduce-hallucinations) and [Citations](https://platform.claude.com/docs/en/build-with-claude/citations) | Extract word-for-word quotes first; a claim without a quote is withdrawn; allow "I don't know". The API returns pointers into the text that are guaranteed valid | Vendor advice, no numbers | The method yes, the API no: it ties us to one provider |
| [Turk-LettuceDetect](https://arxiv.org/abs/2509.17671), 2025 | Models trained to find unsupported text in Turkish answers reach F1 of about 0.73; large models flagged too much | Medium: Turkish, but machine-translated data | Not as a tool; as proof that this check is far from solved in Turkish |

**For us, four gates, cheapest first:**

1. Code: is the quote in the post, word for word? `shared/radar/checks.py` (`locate`) already does this, Turkish quotation marks included.
2. Code: are the claim's numbers in the quote? Also there.
3. A model in a fresh call that sees **only** claim and quote: supported, partly, not? "Partly" is rewritten or removed.
4. The owner: two or three claims picked at random.

Gates 1 and 2 catch invented quotes and numbers, not a true quote with a wrong meaning: "madenlerde denetim başladı" told as "üretim düştü" passes both. Only gates 3 and 4 can see that.

## 4. News and interpretation apart; posts that disagree

| Source | What it says | Strength | Fits us? |
|---|---|---|---|
| [DRAGged into Conflicts](https://arxiv.org/abs/2506.08500), Google, 2025 | Disagreement has kinds, each with its own right answer. Naming the kind first, then writing, raised right behaviour by 9 points on average, and for conflicting opinions from 36% to 73% (one model). Search snippets often lack what is needed to resolve a conflict | Good: 458 questions, expert labels; a model as judge (89% agreement) | **Yes**, simplified below |
| [What evidence convinces models](https://arxiv.org/abs/2402.11782), Berkeley, 2024 | Models prefer text that closely matches the question and largely ignore signs of quality | Good | Yes: the model must not silently pick a winner |
| [Sufficient Context](https://arxiv.org/abs/2411.06037), Google, 2025 | Given some text, models refuse **less** even when it does not hold the answer (one went from refusing 84% to 52%). A separate check "is the answer in here?" was right in 93% | Good: ICLR; the check was tested on 115 cases | **Yes:** ask this before writing |

**The gap:** my searches found **no study that tests an answer split into "what the news says" and "my interpretation"**. What follows is my conclusion from the sources above and our own rules, not a proven recipe.

**How the line could be kept** (order matters more than wording):

1. **Is the answer in the posts?** Yes, partly or no, before anything is written. "No" gives: "Haberlerde bunun cevabı yok", with the searches made and the nearest thing found.
2. **What the news says.** Only claims that passed the gates. A forecast or opinion always names its holder: "banka … bekliyor", never "olacak". A cause counts only if a post states it.
3. **Interpretation, in a second call** that receives the numbered claims, not the posts. Each sentence names the claims it rests on, says what would prove it wrong, and at most two
   causal steps away (notebook, rules 9 and 10). No claim to rest on: not written.
4. **Code checks the border:** a number or company in the interpretation that is in none of its claims is flagged. "Yorum yok" is a valid result.

Example from a practice question. *News:* "Çin'de X madeninde üretim durdu [3]." *Interpretation:* "Kesintiler arzı daraltıyor olabilir. Dayanak: 3, 5. Yanlışlar: üretim verisi düşmezse."

**Posts that disagree:**

| Kind | Example (Fed, copper) | What to show |
|---|---|---|
| Newer replaces older | last week's rate odds and today's | the newest, with date; the older one as the change |
| Different things measured | one mine's output and a country's | both, saying what each measures |
| Real disagreement | two banks, opposite expectations | side by side with holder and date, no winner |
| One seems wrong | two figures for one event | both, marked unresolved |

Five posts repeating one agency report are one source, not five confirmations. Whether code can see that is open.

## 5. Measuring the answer with little work

| Source | What it says | Strength | Fits us? |
|---|---|---|---|
| [The Great Nugget Recall](https://arxiv.org/abs/2504.15068), TREC 2024 | List the facts a good answer must contain, then count them. Best mix: **people write the list, a model does the counting**. Reliable for comparing systems, weaker for one question | Good: large, with professional judges | Yes: 5 to 8 facts per question |
| [Support: people or models](https://arxiv.org/abs/2504.15205), TREC 2024 | Model and human agreed fully in 56%; the model was the more generous one. A second human often sided with the model | Good: 36 topics, 45 systems | Yes: a model filters, the owner samples |
| [Cheap citation judges](https://arxiv.org/abs/2607.08700), PwC, 2026 | For "does the source support it?", eight cheap and expensive models could not be told apart (F1 0.65 to 0.75) | Medium: one built test, partly labelled by models | Yes: no expensive judge needed, none is trustworthy alone |
| [Multilingual judges](https://arxiv.org/abs/2505.12201), 2025 | The same answer is judged differently in different languages (agreement about 0.3; Turkish among the languages). Yes/no and a written reason are steadier than grades | Good: 25 languages, five models | Yes: yes/no questions, checked by the owner |
| [Anthropic's research system](https://www.anthropic.com/engineering/multi-agent-research-system), 2025 | Started with about 20 real questions; people still found what the judge missed. Several agents use about 15 times the tokens of a chat | Practice report | Small start yes, several agents no |

**For us, five numbers per question:** must-have facts found; claims supported (owner's sample); interpretation sentences without a basis (target 0); said "not in the news"
when true; cost. One or two questions **without** an answer in the archive belong in every test. About ten minutes of the owner's time per question.

## What may not hold for Turkish

- Every research number above except Turk-LettuceDetect's comes from English or mixed-language data. Take the **direction**, not the size.
- Words: whether a model knows the words Turkish news writers use is not measured in any source. With changing stems (`kayıp*`, `kayb*`), "not in the archive" can also mean a
  wrong form, so the zero-match check must run on stems.
- Meaning carried by an ending: "düşebilir", "düşmüş", "düşmesi bekleniyor" differ by a suffix. Turning a possibility into a fact is an easy mistake and quote checks do not see it.
- Judges may be less steady in Turkish than in English. Quotes stay in the original; claims are not translated before checking.

## What to take, what to leave

**Take:**

1. Search in the words of the news, checked against the archive; a second round with words from the posts found; then stop.
2. Sift on short text in shuffled batches, "maybe" is yes, read 10 to 15 whole.
3. Quotes first, then the answer; code checks quotes and numbers before any model does.
4. Ask "is the answer in here?" before writing, and let "no" be a good answer.
5. Interpretation in its own call, from numbered claims only, each with its basis and what would prove it wrong.

**Leave, for now:**

- **Embeddings:** the misses were other words, which better searches may reach; the measurement comes first. Reopen if round 2 still misses them.
- **LangChain or another framework:** the flow is four or five calls in a row. No need seen.
- **Several agents, long loops:** cost, and worse citations.
- **Ready-made hallucination detectors, trained rerankers:** a new library for a check that code and one call can start.

## What the owner decides

1. **Who reads?** Subscription or cheap API. Neither is chosen here; both fit the limit on paper.
2. **Share of the allowance per question.** "A small part" needs a number. Suggestion: at most 10%.
3. **How strict?** A partly supported claim: removed (suggested), or shown with a mark?
4. **How far may the interpretation go?** Suggestion for the start: sectors and groups, no single company, no price direction without the basis beside it.
5. **When posts disagree:** always show both (suggested), or may Agent 5 say which is stronger, in the interpretation part?

## Smallest first trial (proposal)

**Test only searching and sifting; no answer is written yet.** The four practice questions already have 310 marks and 26 known misses, so nothing has to be read or marked again
except new posts that turn up.

1. A model gets only the question and writes round 1; then round 2 from the posts found. **How many of the 26 misses come back**, and how many unrelated posts
   with them? The misses, and the example words in section 1, are not shown to the model.
2. The same model sifts the marked posts four times: Eye's sentence; title and first lines; title and matching passage; the last two together. **How many related posts does each throw away?**
3. Suggested bar: at least half of the misses back, and at most 5% of the related posts lost in sifting.

Expected cost: well under $1 by API, or about 40% of one allowance; it calls a model, so it needs the owner's word. It runs on a copy of the database, on the Air.
**Limit:** these questions are known, so a good result shows that it can work, not that it does. The eight measuring questions stay closed until a whole answer exists. If this fails,
better prompts for the answer would not help, and nothing larger was built.

## Not opened

None of these carries a finding above. I know them only from search results.

- **ICD 203**, the US intelligence standard that asks analysts to keep information apart from their judgements: the real-life practice closest to question 4. The site refused or redirected.
- **EBU/BBC, "News Integrity in AI Assistants" (2025)**, which also looked at opinion against fact: blocked, and the copy is gone.
- **Can et al. (2008), "Information retrieval on Turkish texts"**, on stems in Turkish search: the site blocks automated reading.
- **DeepSeek's price page:** not tried; search results disagree, so prices are those in `settings.yaml`.
