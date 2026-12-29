---
doc: Roadmap v2
date: 2026-10-03
status: draft
publish: no
---

# Roadmap v2 — investment-agents

Names of fields, tables, grades, and folders follow `docs/GLOSSARY.md`. Section numbers are unchanged.

## 1. Purpose

Financial freedom in 10 years (at age 43). On that path the system is an **advisor**:
it reads, researches, analyzes, and suggests. **I always make the decision and place the trades.**

- Start: 500 thousand TL · Monthly: stocks 25–50 thousand TL, BES (Turkish private pension) ~9 thousand TL, gold ~5 g
- Spending: 50–75 thousand TL/month · Emergency fund: 3 months of spending
- Goal: nominal ~30 million TL / 800 thousand–1 million $ (in today's money ~10–15 million TL)
- Markets: US + Hong Kong + China A-shares (through İş Bankası) · 5–10 stocks + ETFs
- **Version 1 is US markets only** (NYSE, NASDAQ; ADRs included). Hong Kong / China A-shares are added **later**, once the system is settled.

**Why this system:** Long-term investing, not speculative trading. The agents do the work I now do by hand
(calculation, data checks, news tracking) according to rules → less time each week.

**Working principle — "Think fast, iterate faster":** Keep it simple. If version 1 of a rule is good enough,
write it, build it, run it; see the mistake, fix it. Building and fixing beats thinking so long that nothing gets built.

## 2. Fixed rules

1. Agents only **suggest**. A broker or bank password **never** enters the system.
2. Green list ≠ buy. A score is a **ranking**; every score has a required `reason` sentence next to it.
3. The card is **append-only**. Old entries are not deleted; every entry is dated. One exception: the **header** at the top shows the current state (`status`, `in_portfolio`, `lynch_type`, `grade`, `last_entry`) and only code updates it; every change is also appended as a dated note.
4. Agents do not know each other; they communicate only through files / the database.
5. Simple first: a new feature is added only after the current step counts as "done".

## 3. Four agents

| Agent | What it does | How often | Output | What it does not do |
|---|---|---|---|---|
| **1. Eye** | Reads new Emtia Defteri + Dragonomi posts in full; writes one neutral sentence with a cheap model; maps tags to stock / commodity / sector | 3 passes a day | `articles` table + `Inbox/` | Does not say positive / negative, does not comment, does not score, does not count |
| **1B. Counter** | Counts and ranks which stock / sector / commodity appeared in how many posts over the last 7 days. Code, no AI | Right before agent 2 + on request | ranked list | Does not score, does not read |
| **2. Research** | Top of the Counter list, at most 10 stocks: reads the full text, web search, score + reason; **opens the card** | Once a week (Sunday morning) | `scores` table + card (`card.md`) + `Weekly/` report | Does not do fundamental analysis, does not visit the site |
| **3. Analysis** | Builds the card from financial statements for stocks with `status = watching` (US: SEC; HK/A: uploaded PDF) + sets the grade | When a new filing arrives (see below) | `financials` table + `card.md` + grade | Does not forecast price, does not say buy/sell |
| **4. Portfolio** | My money, not companies: ledger, value and weights, benchmark against SPY and gold, total wealth against the goal, where the new money could go, drop alert, valuation info (section 3, "Agent 4 rules") | Weekly (Sunday) | `holdings`, `prices`, `signals`, `other_assets`, `snapshots` + the portfolio block of the Sunday summary | Does not trade; gives **no** sell signal; uses no AI |

**The card is the stock card.** Each stock has one card; everything about it is there. The card **is born in agent 2**
(first entry: research — score, reason, news summaries); when I start watching it, agent 3 appends fundamental entries
to the same file. As quarters pass, new dated entries are appended at the end and the file grows.

### Flow (architecture, decision: 2026-10-03)

```text
 1. EYE (3 passes/day)    1B. COUNTER        2. RESEARCH (Sunday morning)
 Reads both sites  ──→    Last 7 days  ──→   At most 10 stocks: reads,
 articles table           counts, ranks      web search, score + reason
                                             scores table + CARD opens (candidate)
                                          │
                                          ▼
                              ┌─ ME: "watch XYZ" ────────┐
                              ▼                          │
 3. ANALYSIS (when a new filing arrives)                 │
 Only stocks with status = watching                      │
 financials table + card.md + grade                      │
 (solid / mid / weak / unclear)                          │
                                          │              │
                         grade = solid → GREEN LIST      │
                                          ▼              │
 4. PORTFOLIO (weekly)                                   │
 Green list + my holdings + SPY / gold shadows           │
 new money, alerts, total wealth → Sunday summary ───────┘
                                          │
                                          ▼
                              ME: buy / sell / wait (at the broker)
```

The process is not 100% automatic; an agent does not run when there is nothing to do.

**Sunday order (decision: 2026-10-04):** 1B Counter → agent 2 → agent 3 (asks SEC for new filings) → agent 4 → the summary (code
in `shared/`, reads the database) → Telegram.

### Stock states

Each stock is one row in the `stocks` table:

| Field | Values | Who changes it |
|---|---|---|
| `status` | **candidate** (agent 2 scored it, the card was opened) · **watching** (agent 3 keeps the card) · **archived** (the card stays, no new analysis) | candidate: agent 2 · watching / archived: **only me** |
| `grade` | solid · mid · weak · unclear (from the latest card) | agent 3 |
| `in_portfolio` | yes / no | **only me** (the system is not connected to the broker and cannot know) |
| `added_by` | `counter` (it came from the posts) · `user` (I added it; shown as "added by me") | agent 2 |
| `exchange` | where the stock trades: NYSE, NASDAQ (later HKEX, SSE, SZSE) | mapping (agent 1) |
| `country` | where the company is based (e.g. Alibaba: exchange NYSE, country China → ADR) | mapping (agent 1) |

- **2026-12-15 · Local tracking on purchase.** A confirmed `/bought` on a known ticker also sets its local status to
  `watching` (including a previously archived ticker). No immediate AI job. The usual filing checks apply. A sale does
  not turn tracking off. Explicit archive and unarchive commands still work. Undoing all buys in an automatic watch
  period restores the earlier status unless a later manual choice supersedes it. Older holdings are not replayed.
  Only `desk_status`, the manual research state, is available to the export. The private transition stays on the machine.
- The **green list** is not a separate status: stocks with `status = watching` and `grade = solid`. A stock that comes out solid **enters automatically**, and Telegram sends a message.
- `status` and `in_portfolio` live in the database; code updates the card header at the same time and appends a dated note (e.g. `2026-10-10 · Added to portfolio`).
- A stock that I analyse by hand and that is not in the system yet is added as `candidate` (a status changes only through my
  commands; 2026-10-05).
- **Archive reminder:** watching + not in the portfolio + not solid on the last 2 cards → the Sunday summary asks "archive it?". The decision is mine.

### Agent 1 (Eye) rules (decision: 2026-10-03)

Sites: Ghost; about 100–150 posts a day in total (Emtia Defteri ~30–90, Dragonomi ~50–90), and rising.
No RSS; the **sitemap** (`/sitemap-posts.xml`) gives every post's address and time with no login.
Title, date, and tags are public; the rest of the post requires a member login.

1. **3 passes a day:** 07:00, 13:00, 20:00 (changed from `settings.yaml`).
2. **Finding new posts:** from the sitemap, posts since the previous pass (one request).
3. **Reading:** with my member session (Playwright, log in once on the Air) the **full** post is read.
4. **Not straining the site / not getting blocked:** ~20–30 seconds between pages, a little different each time → a pass ~20 minutes, about 1 hour a day.
   At most ~80 pages per pass; the rest wait for the next pass. If the site says "too many requests" / "access denied", the pass **stops at once**,
   does not retry, and Telegram gets an error.
5. **One sentence:** a cheap model reads the full post and writes **one neutral** sentence: only what the news says;
   no comment, no advice, no positive / negative. Example: "An accident occurred at Rio Tinto's X mine; the article says this could tighten copper supply." Purpose: a quick first look.
6. **Saving:** only the post's plain text is taken from the page (no images / menus). Address, site, title, date, tags,
   one sentence, **full text** (no length cap — deep reads are 15,000+ characters), the `read_deep` and `text_missing`
   flags → SQLite `articles` (Air disk; ~1–2 MB / day). Only the daily list goes to Drive (`Inbox/`): title,
   one sentence, address. Each post is downloaded from the site **once**; agent 2 reads the full text from here and does not go back to the site.
7. **Tag mapping:** every tag goes through one mapping table → company (ticker + exchange, e.g. `union-pacific` → UNP,
   `rio-tinto` → RIO), **commodity** (oil, lithium, cocoa, wheat…), or sector; every row also has a **sector**
   (see "Sector list" below). A cheap model classifies a new tag once and it is saved; if it is wrong, I correct it.
8. **Not taken:** only glossary posts ("Emtia Sözlüğü", "Yatırım Sözlüğü"). Everything else is taken; agent 2 decides whether it is useful.
9. **Cost:** ~150 posts / day, cheap model → roughly 1–5 $ / month (exact figure in the implementation plan).

**What the site probe found (2026-10-11; Hermes on the Air, no login, saved in `~/eye-probe/` on the Air) and what changed because of it:**

10. **Both sites are Ghost, behind Fastly (not Cloudflare), no rate-limit headers; `robots.txt` disallows only `/ghost/`, `/email/`,
    `/members/api/comments/counts/`, `/r/`, `/webmentions/receive/`, `/.ghost/analytics/api/`.** Our own slowness is the only
    protection (rule 4). Archive: Emtia Defteri 11,091 posts (about 60 a day; weekdays 70–96, weekends 15–20; 42% are short
    "emtia-flash" notes), Dragonomi 14,863 posts.
11. **`lastmod` is not a "new post" sign.** On Dragonomi it jumps on thousands of old posts on one day (3,750 on 2026-10-10) —
    mass edits, not new posts. (This replaces "posts since the previous pass" in rule 2.) **A post is new when its address is not
    in the database yet.** The first run is a **baseline**: every address in the sitemaps is recorded as seen, nothing is
    downloaded (the 7-day window of the Counter fills during the one-week check; no backfill). **Guard (my decision, 2026-10-11):**
    if one pass finds more than **200** new addresses, none is read, the pass stops and Telegram gets "unusual number of new
    posts"; `python -m agents.eye --accept-many` reads them anyway (Claude's addition: the Air being off for two days would trip the
    guard, and there must be a way on). A post that is edited later is not read again
    (decided 2026-12-29: every version of a changed post will be kept; not built yet, `DECISIONS.md`). The 80-page cap is for the whole pass; the
    two sites are taken in turn, the oldest new address first (Claude's reading of rule 4).
12. **Without a login:** Emtia Defteri shows nothing (a hard paywall: an empty body and a log-in block, `aside.gh-post-upgrade-cta`);
    Dragonomi shows a cut preview of 500–800 characters (`div.content.post-sneak-peek`, gate `div.content-cta.paid`). **My decision
    (2026-10-11):** a page that carries a gate block is **`text_missing`**: it is not read, not forced and **not tried again**; no
    sentence is written for it. There is **no "log-in ended" stop or alert** (I give my logins; I do not expect a paywall). The pass
    message only says how many pages of the pass were gated. Dragonomi's body also holds an audio player (`div.kg-audio-player`,
    "Yazıyı dinle"): removed before the text is taken.
13. **Login:** Ghost's sign-in is an e-mail link (Dragonomi's page confirms it; Emtia's is a pop-up, same kind expected), so it
    cannot be automated. I log in once in my own browser and copy the request's `cookie` header into `.env`
    (`EMTIA_COOKIE`, `DRAGONOMI_COOKIE`; never in git, never sent to Telegram or to Hermes). The Eye asks with that cookie over
    plain HTTP — **no Playwright for now** (my decision, 2026-10-11; if the Mac check `agents.eye.session_check` shows the cookie
    does not give the full text, Playwright comes back). The cookie is sent only to its own site (a redirect to another host is
    not followed). `read_deep` is agent 2's flag; the Eye only sets `text_missing`.
14. **Tags:** a post's own tags are in its page meta (`article:tag`; Emtia also has them in the JSON-LD `keywords`) as **display
    names**. The `/tag/` links in the page are the site menu. So `tags.tag` is the display name (trimmed, Unicode-normalised) —
    the sitemap's tag list (459 / 1,849 slugs) is not needed. Glossary posts are the ones tagged `emtia-sozlugu` /
    `yatirim-sozlugu` (compared by the tag's slug). The tags are mixed: commodities, themes, regions and countries, companies
    (mostly China on Dragonomi), page types ("Rapor Özetleri"), a few ticker-like (`leu`, `apd`) and some made from a post title.
    `tags.kind` therefore also takes `region` and `other`.
15. **Non-US companies (my decision, 2026-10-11):** a company tag the cheap model places outside the US is stored as a
    non-US `company` (country and exchange when known). **No SEC check, and I am not asked about it.** Only a tag that looks
    US (or an ADR) and fails the SEC name check waits for me. **Exactly (my decision, 2026-10-11):** the model says whether the
    company is **listed in the US (an ADR counts)**. Listed → the SEC check (Alibaba's ADR is checked); not listed → no check,
    no question.
    **The SEC name check looks only at the tag's own text** (my decision, 2026-10-14, audit #20): the name the model gives for the company is not used to
    confirm it, so a model's wrong ticker cannot confirm itself. A brand name that differs from the legal name (Google / Alphabet) waits for my `/tag`.
16. **Login is a cookie, never a password (2026-10-11):** Ghost's sign-in has no password (an e-mail link), so there is no
    password to give the system. I never give the system my e-mail password; the only secret is the cookie header in `.env`.
17. **`Inbox/` (my decision, 2026-10-11):** one file a day, `YYYY-MM-DD.md` (Turkey date), each pass appends its lines: title, the
    one sentence, the address (rule 6).
18. **Subsector list (my decision, 2026-10-11):** Claude drafts it from the tags the first passes collect and I approve it; until
    then a tag's subsector stays empty. It is not needed before the build.
19. **The cookie warning (my decision, 2026-10-12):** when the last 5 pages the Eye read or cut for a site (with its cookie set) were all cut
    by the paywall, the pass message says the login cookie has probably expired and needs renewing. A valid login does not cut 5 in a row, so
    this is a signal, not a guess. It repeats at every pass (3 a day) until a page is read whole. This answers rule 16's open end: posts cut
    by an expired cookie still count in the Counter through their public tags; only the sentence and the full text are lost.
20. **Companies named in the text (my decision, 2026-10-29; found by the first data review):** Emtia Defteri's tags are commodities and sectors, never
    companies, so the Counter saw none of the 38 listed companies the 967 posts talk about (BHP, Rio Tinto, Shell, Aramco ...). A cheap model reads each
    post and lists the listed companies it is **about** (not names only in passing; at most 6; usual English names). The list is saved in
    `articles.companies` (NULL = not asked yet) and the names go through the same tag classifier as a post's own tags (company / US-listed / ticker,
    SEC check, `waiting` for my `/tag`); the Counter counts a post once per company, whether its tag or its text named it. Off by default
    (`settings.yaml` `eye.extract_companies`) until I have read `python -m agents.eye.companies --trial 50`; `--fill` writes the older posts.
21. **Non-US companies (my decision, 2026-10-29; replaces "a non-US company gets no card" for the Sunday summary):** a non-US name mentioned
    at least `counter.card_mention_bar` times in 7 days is listed in the Sunday summary with the three documents I am asked to find and send: the last annual report,
    the last interim report and the latest investor presentation (names I do not want asked about go to `counter.non_us_ignore`). Reading those documents into a card
    is a later step (a plan of its own: no SEC data exists for them, so a model reads the PDF and the auditor checks every figure against a quote). China's
    stocks follow when Dragonomi is added.

### Sector list (decision: 2026-10-03)

Two levels; the AI picks **only from the list** for both (if it writes freely, "Energy" / "Fossil energy" / "Oil and gas"
count as different and the count splits).

| Level | List | Does it change? |
|---|---|---|
| **Sector** | The 11 sectors of GICS, the classification used most widely: Energy · Materials · Industrials · Consumer Discretionary · Consumer Staples · Health Care · Financials · Information Technology · Communication Services · Utilities · Real Estate | Never |
| **Subsector / theme** | A list we will write together (e.g. Aviation, Semiconductors, Artificial intelligence, Lithium) | Only **with my approval** |

If none fit, the model writes `other`; the Sunday summary asks "add a new subsector?".

**The sector before the Eye exists (decision: 2026-10-04):** taken from the SEC industry code (SIC) through a fixed table;
I can correct it. The Eye's tag mapping takes over in phase 4 (`docs/archive/IMPLEMENTATION_PLAN.md`).

### Agent 1B (Counter) rules (decision: 2026-10-03)

1. Code counts, no AI, cost zero. It runs right before agent 2; Hermes can also be asked "what was mentioned most this week?".
2. **Rolling window:** each run looks back 7 days from that day; the count does not accumulate, it starts from zero every time. The 30-day count sits beside it as information.
3. No matter how many times a stock appears in the same post, it counts as **1** (number of distinct posts). Sectors and commodities are counted separately too.
4. **Only US-listed stocks enter the scoring order** (ADRs included). Non-US stocks are counted too, but on the Sunday
   summary they appear only as an information line: "Non-US names mentioned a lot" (the data is ready when the China add-on comes).
5. **A stock that already has a card does not enter the ranking** (it is not scored again). But the Sunday summary has one line: "Stocks with
   a card mentioned a lot this week: XYZ (12 posts)" — I decide whether it gets scored again.
6. **How phase 5 builds the Counter (my decisions, 2026-10-11):**
   - The 7 days are counted on the post's **published** date (the date it was read, if the page gave none).
   - A post cut by the paywall (`text_missing`) is counted: its tags are on the page.
   - Only **confirmed** tags are counted. A tag that waits for my `/tag` is in no ranking; the output has one line saying how many wait.
     A tag not classified yet is counted nowhere and noted.
   - Two tags that map to one company (the same ticker) are one stock; a post counts once.
   - The "mentioned a lot" bar for a stock that already has a card: **6 posts in 7 days**.
   - A sector's count comes from **sector** tags only; a company tag adds nothing to a sector.
   - Order: posts in 7 days, a tie → posts in 30 days, then the ticker. Only entities mentioned in the last 7 days are listed.
   - The result is stored in the table `counts` (database version 8): one run = the rows with one `run_at`, never deleted; agent 2
     reads the latest run (agents talk only through the database, fixed rule 4). A stock with a card is stored with no rank.
     `mentions` points for agent 2 (1–2 posts → 0, 3–5 → 1, 6+ → 2) are stored with each stock. The numbers (7, 30, 10, 6, 3, 6) are
     in `settings.yaml` `counter:`; they are starting values.
   - `python -m agents.counter` counts, stores and prints; `--show` prints the latest stored run. Hermes can also read `counts` for
     "what was mentioned most this week?".
   - Built before phase 4 is done: an exception to fixed rule 5 (my decision, 2026-10-11).

### Agent 2 (Research) rules (decision: 2026-10-03)

1. **Once a week** (Sunday morning), **at most 10 stocks** from the top of the Counter list. Reason: long-term investing;
   I keep control. If budget / quota gets tight, the number drops.
2. **It does not visit the site;** it reads the full text from `articles`. (A post flagged `text_missing` is **not** fetched again: Agent 1 rule 12 and the 2026-10-11 decision; the earlier "once more" exception was dropped. Corrected 2026-10-14, audit #21.) At most 12 posts per stock are read in a week (`reading.tone_for`, `max_posts`); a stock's alerts look at the last 2 days (`shared/alerts.py`); the schedule hours live in Hermes's cron jobs (`docs/SCHEDULE.md`), `settings.yaml` `hours` is only a reference.
3. **"Actually reading":** a strong model + reading against set questions (what is said about the company, which figures are there,
   is it an event or a general comment) + a **quote from the post** for every claim. The post is flagged `read_deep`; it is not read again.
4. **Commodity → stock link, from the company to the commodity:** the first time a stock is researched, one web search: "Which
   commodities is this company tied to?" → `commodity_links` table (company, commodity, **role**: producer / user, source). Role matters: when cocoa
   gets expensive it is good for the producer and bad for the chocolate maker (user). Kept only for stocks we care about.
   Use: when a commodity's news rises, it feeds the `sector_tailwind` score of linked stocks; a commodity story that affects a stock in my portfolio
   shows up on the Sunday summary.
5. **The card is born here:** `Investing/Stocks/<TICKER> - <Company name>/card.md` is opened on Drive; the first entry is a research
   entry (score, reason, news summaries). The stock becomes **candidate**.
6. **Score:** below.
7. **A stock I add myself (decision: 2026-10-04)** — e.g. one the abi recommends: `/watch X` for a stock with **no card** runs
   agent 2 at once for X alone (its normal weekly run does not change). It opens the card with a research entry: score + reason;
   with no posts, `mentions` = 0 and `tone` = 1 (neutral); news and the commodity link come from a web search, used only for this
   card. The stock is marked **"added by me"** (`added_by: user`) and shows with that label in the week's ranking. Then X goes to
   `watching` and agent 3 writes the first fundamental entry (the balance-sheet analysis). A note can say where it came from
   (`/watch X recommended by abi`).
8. **How phase 5 builds Research (decisions of 2026-10-11; built early under the exception to fixed rule 5; the web-search choice is
   Claude's recommendation and stands until I say otherwise):**
   - **Who:** the first `top` (10) US stocks without a card in the latest `counts` run. Run the Counter first; with no run, Research says so.
   - **Reading and tone:** the strong model reads each post of the last 7 days that mentions the stock, one call per post, and gives a
     label (positive / negative / neutral), one sentence of what is said, whether it is an event or a general comment, and a **quote**.
     Code checks the quote is in the post word for word; if not, the label becomes neutral and a note says so. A post read before for
     the same stock is not read again (table `readings`, `articles.read_deep = 1`). A post cut by the paywall (`text_missing`) cannot
     be read and is not counted in the tone. Tone points: net = positive − negative; ≤ −2 → 0, −1…+1 → 1, ≥ +2 → 2.
   - **News flow:** one strong-model call with **web search** per stock a week (Anthropic's web search tool `web_search_20260209`,
     about 0.01–0.05 $ a call; only the Anthropic provider of the strong job can do it — if it cannot, `news_flow` is `unclear` = 1).
     Every event has a source address, a quote, its scope (`company_specific` / `general_risk`), and its class (one of the 5 serious
     negatives of the score rules, `important_positive`, or `other`). A company-specific serious negative is checked: the source page is
     fetched (plain GET, no login), the quote must be on the page (code), then the auditor's event card (card 4) must pass, and the event
     must be from the last 12 months. Not confirmed → not counted and a note says why (`news_events`). Points: a confirmed serious
     negative → 0; none and at least one company-specific important positive with a source → 2; otherwise 1.
   - **Commodity link:** the first time a stock is researched, one web-search call; the commodity must be a name from `settings.yaml`
     `commodity_symbols` (so it has a Yahoo price), the role `producer` / `user`, with a source address → `commodity_links`. Checked
     once (`stocks.commodity_checked`). The price job also fetches the linked commodities' symbols.
   - **Sector tailwind (code):** item A: the stock's sector fund (XLE …) is above its 40-week average of weekly closes. Item B: if a
     linked commodity has a price: a producer's commodity above its 40-week average, a user's below it; otherwise (no link or no price)
     the sector fund beat SPY over the last 13 weeks. Less than 40 weeks of prices → item A fails with the reason "not enough price
     history". The stock's sector: the tag's GICS sector, else SEC's industry code table.
   - **Quick health (code, SEC):** the 5 checks of the score rules, computed from SEC's annual figures with the same free-cash formula
     as agent 3. 5 computed: ≤ 2 passed → 0, 3–4 → 1, 5 → 2. 3 or 4 computed: all passed → 2, one short → 1, else 0. Fewer than 3
     computed → `unclear` = 1. A share-count jump that looks like a split is not counted as dilution (that check is `unclear`).
   - **Score:** code adds the five points; every criterion has its reason sentence. `scores` holds one row per stock per ISO week
     (`2026-W41`); a rerun in the same week replaces it. The `mentions` points come from the Counter's row.
   - **The card is born:** a `stocks` row (`candidate`, `added_by: counter`, CIK from SEC), the card on Drive with the story (2 sentences
     from the news call), and the first entry `## <date> · research · agent_2` with the YAML block (score, the 5 criteria with reasons,
     events with sources, commodity links) and `### Summary`. Prose and figures follow the card format.
   - **Output:** `Weekly/YYYY-MM-DD-research.md` and a Telegram message (the ranking, the reasons in one line each, what was not confirmed).
   - **`/watch X` for a stock with no card** runs Research for X alone (mentions 0, tone 1, `added_by: user`), then `watching`. `/candidates`
     shows the latest week's ranking with reasons.
   - **Cost:** about 1–2 $ a week with Sonnet 5.5 (10 stocks × reading + two web calls); inside the 25–30 $ budget.
9. **Phase 6 (decisions of 2026-10-11; Claude's proposals, built to be tested):**
   - **The Sunday chain** `python -m shared.sunday`: Counter → Research → Analysis weekly → Portfolio weekly → the summary. A failing step
     is reported and the next ones still run. One message at the end.
   - **The summary** (code, from the database) has: new candidates and their scores · card changes of the week · stocks with a card mentioned a
     lot · non-US names mentioned a lot · tags waiting for my `/tag` · tags marked `other` (subsector questions) · data still `unclear` and open
     missing-data requests · archive reminders · the portfolio block · AI spend this month. Saved as `Weekly/YYYY-MM-DD-summary.md`;
     `/summary` shows the latest.
   - **`/status` warnings:** a job `running` for more than 1 hour; a backup older than 36 hours.
   - **Immediate messages** `python -m shared.alerts` (hourly, each alert once, table `alerts_sent`): a holding's grade dropped · a stock became
     `solid` (green list) · a pending drop alert · an auditor `fail` on a card · the AI spend reached the 10 $ warning.
   - **Schedule** (Turkey time; written for Hermes script-only jobs in `docs/SCHEDULE.md`): prices 03:00 · backup 04:00 · Eye 07:00 / 13:00 / 20:00 ·
     alerts every hour at :05 · Sunday 09:00 the chain.
   - **An important positive must be fresh (my decision, 2026-10-14):** for `news_flow`, a company-specific important positive counts only if its date is
     within the last 90 days (`settings.yaml` `research.positive_max_age_days`); an older one, or one without a usable date, is kept in the card as
     `not_confirmed` with the reason and gives no points (the news flow stays at 1). Found on the first real run: FCX scored 2 on an item of 2026-02-18.

### Score rules (decision: 2026-10-03)

5 criteria × 0–2 = **10 points**. The score is a **ranking**, not a buy; each criterion has a required `reason` sentence.
Principle: **code does the arithmetic**; the AI only sets labels (with a quote), and code computes the score from the labels.
Thresholds are starting values; they are adjusted after looking at the first weeks.

| Criterion | Who / data | 0 points | 1 point | 2 points |
|---|---|---|---|---|
| **1. `mentions`** | Code · Counter (last 7 days, distinct posts) | 1–2 posts | 3–5 posts | 6+ posts |
| **2. `tone`** | An expensive model marks each post positive / negative / neutral + a quote; code: net = positive − negative | net ≤ −2 | net −1…+1 ("mixed") | net ≥ +2 |
| **3. `sector_tailwind`** | Code · Yahoo prices (free, no AI / web search) | — | one of the 2 items below | both |
| **4. `news_flow`** | Expensive model + web search; every event has a source, split into `company_specific` / `general_risk` | at least one **serious negative** event | no serious negative | no serious negative **and** at least one important positive (large contract, new product, raised outlook…) |
| **5. `quick_health`** | Code · SEC (free) | 0–2 checks passed | 3–4 passed | all 5 passed |

**3. `sector_tailwind` — 2 items (each +1):**
- The stock's **sector fund** (the US fund for each of the 11 sectors, e.g. XLE energy, XLK technology) is **above its 40-week average** today (a general rise over the last ~9 months = wind at the back).
- **A linked commodity is favorable for the company's role:** if it is a producer, the commodity price is above its 40-week average; if it is a user, below
  (an oil rise is good for a producer, bad for an airline). If there is no linked commodity / no price data: the sector fund beat the S&P 500 over the last 13 weeks.
- **Missing data is `unclear` = 1 point, never 0 (my decision, 2026-10-14, audit finding #7):** if the sector is unknown (no sector fund), or the fund's or the benchmark's
  prices are too short to judge an item, the whole criterion is 1 point with the reason `unclear — …`.

**4. Serious-negative list (fixed; each such event is checked by the AI auditor — "AI auditor" below):** accounting / auditor problem · bankruptcy risk / debt restructuring · a company-specific
official investigation · profit warning + cut outlook · sudden departure of the CEO / CFO.

**5. `quick_health` — purpose:** a pre-screen for "is it worth spending money on fundamental analysis?"; the deep analysis is agent 3. Thresholds are **deliberately
loose** (the old system was too tight and no stock entered the green list). 8 figures from SEC: revenue, operating profit, operating cash flow,
capex, stock comp, cash, debt (current portion + convertible included), share count.

| Check | Passes if… |
|---|---|
| Profit | latest-year operating profit > 0 |
| Cash | free cash flow (operating cash − capex − stock comp; the single definition in agent 3 rules) > 0 in at least 2 of the last 3 years |
| Shrink | revenue grew at an average annual rate > 0% over 3 years |
| Debt | net debt / free cash flow < 4 years, or cash greater than debt |
| Dilution | share count has **not risen** by more than 10% in 3 years (new shares shrink the owner's slice) |

**When data is missing — `unclear`:** a check that cannot be computed is not counted as a fail and is left out of the arithmetic ("missing data ≠ bad"). If fewer than 3 checks
could be computed, the result is **unclear → a neutral 1 point** ("neither reward nor penalty"); the card and the Sunday summary say so plainly
(e.g. "quick_health: unclear — free cash flow was not found"). At the candidate stage I am not asked for data.

**SEC data:** free, no API key (an email on the request), 10 requests per second. US companies file 10-K (annual) + 10-Q
(quarterly); ADRs mostly file only 20-F (annual) → an ADR card is updated once a year. Companies can report the same figure under different names
(IFRS names on ADRs): the code has a list of possible names for each figure; the first one found is used, and a new name
is added to the list when it shows up. The US side is ready in the old project (to be brought over).

### Agent 3 (Analysis) rules (decision: 2026-10-03; tried on 10 real companies and checked by 2 external reviews — `BAGLAM.md` section 9, `docs/archive/reviews/`)

**Approach — quality first, the shape from Lynch:**

1. **First the company's type** (Peter Lynch): `fast_grower` · `stalwart` · `slow_grower` · `cyclical` (+ `unprofitable`, below).
   `turnaround` and `asset_play` are out of scope in version 1 → `unclear`. Code sets the type from the figures, the AI checks it against the
   business description, and I can correct it.
2. **Out of scope — for now (by business model, not by GICS sector):** `bank` · `insurance` · `reit` ·
   companies with no revenue yet (`pre_revenue`, e.g. early-stage biotech) · `utility` (electricity, water, natural-gas distribution).
   Why: "think fast, iterate faster" — first the companies where the 10 measures work well; add the others later if needed.
   An out-of-scope stock is marked "unclear — out of scope: <reason>". Payment companies such as Visa / Mastercard are
   **in** scope (Visa is "Financials" in GICS but is not a bank).
   **Where the label lives and who sets it (decision: 2026-10-05):** a field of its own, `stocks.out_of_scope` (one of the five
   labels; empty = in scope). Why a field of its own: `lynch_type` is the company's growth type, and mixing the two would blur
   both; with its own field the Sunday summary and Hermes can list these stocks, and the label can change on a later run (a
   `pre_revenue` company starts selling). Code sets it on every agent 3 run from SEC's industry code (SIC): `bank` 6021–6036 ·
   `insurance` 6311–6399 (health insurers such as UnitedHealth, SIC 6324, fall here too) · `reit` 6798 · `utility` 4911, 4923,
   4924, 4931, 4932, 4941, 4991 · `pre_revenue` = no revenue in any of the last 3 annual reports (a revenue that is not found
   also goes to `missing_data`, so a missing name is caught). The card entry then says `grade: unclear` and
   "unclear — out of scope: bank (SIC 6021)"; the 10 measures and the price line are not computed.
3. **Code measures and raises questions; it does not judge:** e.g. "there is a loss" → "why this loss?". The AI writes the reason from the annual report
   **with a quote** (e.g. "the loss is from a new warehouse investment; gross profit is growing 30%; operating cash is positive"). Figure + reason
   sit side by side on the card; the decision is mine. (The Amazon lesson: a loss by itself is not weakness.)
4. **I do not invest in a business I do not understand:** the card's first line is a Lynch-style 2-sentence story; if I do not understand it, I do not start watching it.
5. **The AI writes the first thesis** (why it is owned, at most 3 points + 3 things that would break it). Later entries do not rewrite it;
   they only check whether it still holds. I can correct it with a `note` entry.
6. **Filings read:** 10-K (US companies) and 20-F (foreign companies / ADRs), in both the `us-gaap` and the `ifrs-full` taxonomy;
   each taxonomy has its own synonym lists. 20-F filers are annual only. Measures are ratios, so the reporting currency does not
   matter; only the price line converts currency (Yahoo FX rate, free).

**10 measures (Python computes all of them; each is computed for every company and shown on the card):**

| # | Measure | In plain words | From |
|---|---|---|---|
| 1 | `revenue_growth_3y` | by what percent a year sales are growing (3-year average annual growth) | Lynch, Fisher |
| 2 | `margin_stability` | what remains of $100 of sales after product cost; did the latest year fall — against the previous 4 years and against last year? **If there is no gross margin, the stability of the operating margin.** Compared only with the company's own past (companies define "cost" differently) | Smith, me |
| 3 | `operating_margin` | what remains of $100 after all operating expenses | Buffett |
| 4 | `capital_return` | how many dollars a year each $100 tied up in the business earns (Smith's definition, formula below) | Buffett, Smith |
| 5 | `cash_conversion` | how much of $100 of paper profit arrives as cash | Smith, Piotroski |
| 6 | `interest_cover` | operating profit as a multiple of interest; **not required if cash > debt** | me, Smith |
| 7 | `debt_years` | net debt ÷ free cash (3-year average). If negative: "does not produce cash from the business, and has debt" (**⚠ research item**) | Buffett |
| 8 | `share_count` | dilution or buyback | Buffett, Lynch |
| 9 | `gross_profit_growth` | is the real business growing in a company that is losing money | Lynch |
| 10 | `cash_runway` | for a company burning cash, cash on hand ÷ annual cash burn (3-year average); if debt exceeds cash, a note on the card ("part of the cash on hand is debt") | Lynch |

Formulas:
- **Missing is not zero** (both external reviews): a figure that is not found stays `not_computed` and goes to the ledger;
  zero is used only when the filing really says zero. This applies to capex, free cash, liquid assets, dividends, net profit and the
  price line. A multi-year average uses the years that exist; with fewer than 2 years it is `not_computed`.
- **Liquid assets = cash + short-term investments + current marketable securities** — the parts are **added**, not tried as
  alternatives. Short-term investments: `ShortTermInvestments` · `OtherShortTermInvestments`; marketable securities:
  `MarketableSecuritiesCurrent` · `MarketableSecurities` (only when no noncurrent line sits next to it; Coca-Cola renamed its line
  in 2021); a partial tag (`AvailableForSaleSecuritiesDebtSecuritiesCurrent`, …) only if nothing else is found.
  (The trial missed these at Coca-Cola, Nvidia, Nike and Pfizer; Nvidia uses a company-only tag that SEC's standard data never shows.)
  **Nvidia, 2026-10-06:** its July 2026 10-Q reports the marketable securities as `DebtSecuritiesCurrent` (34.1 bn $; cash 22.4 +
  34.1 = 56.6 bn $, the figure in the filing) — added to the marketable-securities list, tried after the two older names.
  **A part reported the year before but missing this year (decision: 2026-10-05):** the total is still computed (the part counted
  as not held), with a `data_check` flag and a `missing_data` row, so I am asked to check it.
- Capital return (per year) = operating profit × (1 − tax rate) ÷ (total assets − current liabilities − liquid assets);
  tax rate = tax expense ÷ pre-tax profit (between 0 and 35%; 21% if there is no profit; a profitable year with no tax figure is
  `not_computed` — 2026-10-05). Equity / debt are not used
  (a company with negative equity, such as Starbucks, produced a nonsense result like 105%; the figure also does not depend on the debt number).
  **The grade uses the worse of the 3-year and the 5-year average** — Smith's test is a *sustained* high return; a 5-year average
  can carry old good years (Pfizer: 5-year 12% ➖, last 3 years 5% ❌). **Exception: `cyclical` uses the 5-year average only**
  (on purpose: the bottom of the cycle must not punish it alone).
- If operating profit is not reported (Nike, Pfizer, Dow): **pre-tax profit − net interest income** (a net-interest tag such as
  `InterestIncomeExpenseNonoperatingNet`; Nike: 3.900 − 0.050 = 3.850, the same as Nike's own figure). With no net tag, net interest
  income = interest income (`InvestmentIncomeInterest` · `InterestIncomeOther`) − interest expense — both accrual figures, never
  cash interest (Pfizer, Dow). If neither works → `not_computed`. The card says it is approximate.
- Interest cover = operating profit ÷ interest expense. **Cash interest paid (`InterestPaidNet`) is never used in 3, 4, 6 or the
  fallback**; it may appear only as an info line.
- Net profit synonyms: `NetIncomeLoss` · `NetIncomeLossAvailableToCommonStockholdersBasic` · `ProfitLoss`.
- Fiscal-year ends less than 10 days apart are the same year (52/53-week years).
- **Free cash = operating cash − capex − stock comp** (one definition, everywhere; Buffett: "pay is pay").
  Stock comp: SEC `ShareBasedCompensation` → `AllocatedShareBasedCompensationExpense` (94% of 1,688 companies);
  fallback: Yahoo cash-flow statement ("Stock Based Compensation"). It also appears as its own line on the card. Example: Snap's free
  cash +0.44 → −0.58 billion $ after stock comp is subtracted; at Nike, stock comp is 33% of free cash. (The 10-company trial was run before this
  definition; the prototype will be updated.)
- **7 and 10 use the same base:** average free cash flow of the last 3 years (so a one-off payment does not wreck a single year).
- **Share count:** adjusted for splits — a jump of 2, 3, 4, 5, 10… times **or the reverse (1/2, 1/10 …, reverse split)** in the SEC
  figure, adjusted **only if Yahoo's split history confirms it** (only whole-number ratios count; Yahoo also lists spin-offs such
  as Pfizer's "×1.054"). Unconfirmed → no adjustment, a flag ("possible merger"), and the measure is `not_computed`. SEC's later
  filings may already be restated (Nvidia ×4 in 2021). The IPO year is skipped (the first year's figure misleads).
- **Margin stability = the worse of** (latest − average of the **previous 4** years) and (latest − previous year), in percentage points.
  Years with a margin beyond ±100% or revenue below 10% of the latest year are left out (Rivian's early years gave a meaningless
  +223 points); fewer than 3 years left → `not_computed`.
- **Gross-profit growth:** just turned from a loss to a profit → ➖ "just turned from a loss to a profit"; a loss both 3 years ago
  and now → ❌.
- **Profit years** (for the type rules): the sign of operating profit; if it is missing, the sign of pre-tax profit (sign only, not the
  amount); if both are missing the year is not counted; fewer than 3 years with data → type `unclear`.

**Thresholds (starting values; adjusted with the trial set + the acceptance test):**

| # | Measure | ✅ | ➖ | ❌ |
|---|---|---|---|---|
| 1 | Revenue growth (3-year average) | ≥ 15% | 8–15% | < 8% |
| 2 | Margin stability (the worse of: latest − previous 4-year average, latest − previous year) | drop ≤ 1 percentage point | drop of 1–3 percentage points | drop > 3 percentage points |
| 3 | Operating margin | ≥ 15% | 5–15% | < 5% |
| 4 | Capital return (worse of 3-year and 5-year average; `cyclical`: 5-year) | ≥ 15% | 8–15% | < 8% |
| 5 | Cash conversion (3-year average) | ≥ 80% | 50–80% | < 50% (not computed if net profit ≤ 0) |
| 6 | Interest cover | ≥ 8 times or cash > debt | 3–8 times | < 3 times |
| 7 | Pays down debt | ≤ 3 years or cash > debt | 3–5 years | > 5 years, or does not produce cash from the business and has debt |
| 8 | Share count (5 years) | down / flat | +0–10% | > +10% |
| 9 | Gross-profit growth (3-year average) | ≥ 20% | 10–20% | < 10% |
| 10 | Cash runway | ≥ 3 years or the business produces cash | 1.5–3 years | < 1.5 years |
| 10* | **The same — a fast grower that does not produce cash from the business** (Rivian type) | ≥ 5 years | 3–5 years | **< 3 years** |
| T | Dividend covered by cash (5-year total) | free cash ≥ dividends paid | — | not covered |

**Debt (one judgment in the grade, 6 + 7 together)** — "debt is fine if it is used well": the interest-cover mark is the base; if the
paydown time is ❌, it drops one step (✅ → ➖, ➖ → ❌). If interest cannot be found, use measure 7's mark.

**Type rules** (in order; the first that matches wins):

| # | Type | Rule |
|---|---|---|
| 1 | `cyclical` | sector Energy / Materials, **or** a cyclical industry by the SEC SIC code: semiconductors, autos, airlines, shipping, homebuilding, chemicals, steel, mining (Lynch's biggest trap: a cyclical at its peak looks like a fast grower) — **the sector / SIC test applies only if the company made a profit in at least 1 of the last 5 years** (no profit, nothing to cycle: Rivian has an auto SIC code but is `unprofitable`; can be revised later) — **or** the last 5 years include both profit years and loss years |
| 2 | `unprofitable` | profit in fewer than 4 of the last 5 years **and** it burns cash (3-year average free cash < 0) — the Rivian type |
| 3 | `fast_grower` | revenue 3-year average ≥ 15% (a loss-maker that produces cash stays here — the Amazon type) |
| 4 | `unprofitable` | profit in fewer than 4 of the last 5 years (produces cash but grows slower; like Snap — Lynch would not call this a stalwart) |
| 5 | `stalwart` | 5–15% |
| 6 | `slow_grower` | < 5% |

Because rule 1 catches mixed profit / loss years, `unprofitable` in practice means "a loss in every year". Known limit: a company that
was a loss-maker and then turned profitable (e.g. Uber) gets `cyclical`.
"Profit in fewer than 4 of the last 5 years" counts **loss years** (2 or more): a year with no data is not a loss, so a young company
with 3 profitable years is not `unprofitable` (phase 1 audit, 2026-10-05). If revenue growth cannot be computed, the type is
`unclear` rather than a guess (2026-10-05).

**Decisive measures (by type; in football, a striker is judged on goals and a goalkeeper on saves):**

| Type | Decisive measures |
|---|---|
| `stalwart` | 2 margin stability · 3 operating margin · 4 capital return · 5 cash conversion |
| `fast_grower` | 1 revenue growth · 9 gross-profit growth · 2 margin stability · 10 cash runway · 8 share count |
| `slow_grower` | 2 margin stability · 4 capital return · 5 cash conversion · debt · T dividend |
| `cyclical` | 4 capital return (5-year average) · debt · 8 share count |
| `unprofitable` | same as stalwart (2, 3, 4, 5) |

All 10 measures are computed for every company and shown on the card; if a measure that is not decisive gets ❌, the AI is asked "why?"
(the answer goes on the card) and the grade does not change.

**Grade rule:**

```text
solid    = none of the decisive measures is ❌  AND  at least half are ✅
weak     = 2 or more of the decisive measures are ❌
mid      = everything in between
unclear  = more than half of the decisive measures could not be computed, or out of scope
shrink   = if the 3-year average revenue growth is negative, the grade cannot be solid (mid at best); shrink_rule: yes
fast_grower safety = if operating margin is ❌ and it burns cash (3-year average free cash < 0), the grade cannot be solid (mid at best)
```

**A decisive measure that cannot be computed (decision: 2026-10-05):** the grade rule stays as it is, but the card gets a
`data_check` flag that says which measure, why (e.g. "operating profit not found") and on how many decisive measures the grade
rests (e.g. GE: "solid" on 2 of 3, capital return not computed).

**Flags (they never change the grade; each one sends a "why?" question to the AI, answered with a quote on the card):**
one-off (operating cash fell more than 30% over 2 years while net profit rose — e.g. Coca-Cola's 12 billion $ tax deposit and
fairlife payment; or a gain on a sale explains most of operating profit — e.g. Boeing's 9.6 billion $ in 2025) · free cash negative
in the latest year and falling for 3 years (Dow) · data check over the last 3 years: liquid assets **fell** more than 50% in a year
(a rise is normal in growing companies; Nvidia's 43.2 → 10.6 caught its company-only tag) or debt changed more than 30% ·
**borderline** (within 10% of a threshold, including dividend cover; shown, no grade change) · lease-heavy (operating leases shown separately, not in the grade —
both reviews: a rough lease adjustment counts rent twice) · acquisitive (info line: money spent on acquisitions; free cash does not
include it).

**Price does not enter the grade; it is a separate line on the card** (quality first; green list ≠ buy): PEG ≤ 1 attractive · 1–2 fair · > 2 expensive ·
Lynch dividend ratio (for dividend payers) ≥ 2 attractive · 1–2 fair · < 1 expensive · free-cash-flow yield ≥ 5% attractive ·
2–5% fair · < 2% expensive. If there is no profit / profit is falling, PEG is `not_computed`; the cash yield still works.

**SEC data — synonym method:**

- **Code** pulls the figures; the AI does not invent figures. One request brings the company's whole history (annual 10-K; US companies also have quarterly
  10-Q, ADRs do not).
- Names are not free-form: they are chosen from the SEC's official dictionary; companies' custom names do not arrive in this service.
- Each figure has a **synonym list** (by figure, not by company). For **each year separately**, code tries the list in order and
  takes the first one found → a company that renames a tag is caught on its own (Coca-Cola: 2023 `LongTermDebt`, 2024
  `LongTermDebtAndCapitalLeaseObligations`).
- Debt = the sum of the pieces (long-term + current portion + short-term + convertible); the pieces can overlap → **⚠ research item,
  must be checked by hand in the acceptance test.** The group `LongTermDebtNoncurrent` + current portion (`LongTermDebtCurrent` /
  `DebtCurrent`) is tried **before** `LongTermDebt` (Pfizer 2020: `LongTermDebt` held a single 4 billion $ item, the true total was
  ~40 billion $). **A group counts only if all of its parts are found** (convertible group: any part) — the prototype once took
  Boeing's current part alone (8.5 instead of 53.9 billion $). Short-term borrowings are added only when the group does not
  already include them, and only one of `ShortTermBorrowings` / `CommercialPaper` (the first often includes the second). Code builds
  every candidate total; if they disagree, a flag. Flags: debt suddenly drops to zero from one year to the
  next · debt is larger than total liabilities · debt changed more than 30% in a year. Debt of a business held for sale and
  operating leases remain informational. **2026-12-18 update, superseding the order above and rule 30 below.**
  For US GAAP prefer lease-inclusive debt balances for the exact date. Reconcile short-term borrowings and maturities
  before adding separately reported finance leases once to debt that excludes them. Never add operating rent or trade
  payables. Conflicting inclusive balances or ambiguous finance lease coverage produce a data check and no debt grade.
- **A company with no debt (decision: 2026-10-06; Palantir):** a year with no debt figure at all is not always a gap — a company
  without borrowings has no debt line. Code counts the debt of an end as **0 (assumed)** only when **all** of these hold:
  (1) no debt group is complete for that end; (2) no debt-balance name (the group names, `ShortTermBorrowings`,
  `CommercialPaper`, `DebtInstrumentCarryingAmount`, `NotesPayable`, `SeniorNotes`, `SecuredDebt`, `UnsecuredDebt`,
  `LineOfCredit`, `LongTermLineOfCredit`) has a value other than zero with a period end in the 12 months up to that end;
  (3) interest expense, if reported, is at most 1% of revenue (a fee on an unused credit line is not debt service — Palantir
  paid about 3 million $ in 2023); (4) cash and revenue are found for that end. **Also zero:** a complete-looking group where every
  part found is zero and only the other part is not reported (Palantir 2021: `LongTermDebtNoncurrent` = 0, no current-portion line).
  An unused credit line is not debt (the line's size is not a balance). The card gets one info line
  ("debt: none reported, counted as 0 (assumed)", with the years); there is **no** `missing_data` row for debt or for the interest
  expense of those years, and the debt measures use 0 (so `cash_over_debt` applies). If any condition fails, nothing changes: the
  figure is `not_computed`, the ledger asks, and I can answer with `/data`. A company that reports its debt under a name we do
  not know and also pays real interest is caught by (3) or (2); the synonym list is filled from the ledger as before.
- **Consistency checks:** gross profit = revenue − cost · margin 0–100% · a sudden drop to zero / a 10-times jump → flagged.
  **No year is dropped (decision: 2026-10-05):** the flag says "check the figure" (Rivian 2021 → 2022 is a real jump).
- **Trace:** the card records which name and which filing each figure came from.
- **Ledger:** a figure that cannot be found becomes `not_computed` and is written to the SQLite `missing_data` table (date, ticker, year,
  figure, names tried, status: `open` / `tag_added` / `absent`). One line on the Sunday summary; Hermes can be asked.
  The synonym list is filled each week from this ledger.
- **Coverage (2026-10-03, 1,688 US companies, assets ≥ 1 billion $, reporting operating profit):** revenue 98% · operating cash 98% ·
  share count 96% · interest expense 90% · capex 87% · debt (at least one piece) 85% · gross profit 67% (most of the gaps
  are not a missing name; the company never reports the figure — like Visa).

**Tests:** the trial set also includes **trap examples** (a fast grower that loses money on purpose → must not come out weak; high margin but
shrinking → must not come out solid; high debt but used well; a cyclical at its peak; a reverse split; an acquisitive company).
**Golden set:** the 10 trial companies with their expected grades (`BAGLAM.md` section 9); after every rule change code reruns them and
reports which grade changed. **Acceptance test (UAT) at least 20 stocks**, figures compared by hand with the 10-K / 20-F — always
liquid assets and total debt against the balance-sheet lines; flagged rows first; the export includes the tag used, the raw fact, tax
and the parts of liquid assets and debt. Approval comes after that.

**Valuation (2 measures):**
- Lynch's **PEG** ratio: P/E ÷ annual earnings growth (%); ≈ 1 fair, < 1 attractive, > 2 expensive. **Growth is capped at 25%**
  (Lynch: faster than that does not last; Nvidia's uncapped PEG came out 0.15). Growth comes from past figures; **analyst estimates
  are not used.** There is no numerical floor (Lynch has none either); if earnings growth ≤ 0, PEG cannot be computed.
- **Lynch's dividend-adjusted ratio** (also, for companies that pay a dividend): (earnings growth % + dividend yield %) ÷ P/E;
  Lynch: < 1 weak, 1.5 is all right, ≥ 2 is what you want. It corrects PEG's unfairness to a slow grower that pays a dividend (such as Coca-Cola).
  (The same idea is used today under the name "PEGY", flipped: P/E ÷ (growth + yield).) If earnings growth ≤ 0 it is not computed
  either (decision: 2026-10-05; e.g. Nike).
- **Free-cash-flow yield:** free cash flow ÷ market value ("if I bought the whole company today, what percent of my money comes back
  as cash per year?"). Free cash = operating cash − capex − stock comp (the single definition above; SEC); **the main value uses
  the 3-year average free cash**, the latest year is shown next to it (Coca-Cola: latest 1.4%, 3-year 1.7%). **Market value =
  Yahoo's ready-made market value in USD** (decision: 2026-10-05 — it is right for ADRs and share classes, where price × SEC
  share count is not: TSMC 1 ADR = 5 shares; Berkshire's SEC count is in A shares). If Yahoo has none, everything that needs it
  (FCF yield, P/E, PEG, the dividend ratio) stays `not_computed` (null) for now; what to do then is my decision later. The card
  also shows the 5-year path of free cash flow.
- **PEG growth = diluted earnings per share, 3-year growth** (split-adjusted; P/E is a per-share ratio, so growth is per share too —
  Lynch also worked per share), capped at 25%.
- **P/E and dividend yield are computed from SEC figures:** P/E = market value ÷ (latest net profit × FX); dividend yield = latest
  dividends paid × FX ÷ market value. From Yahoo only price, market value (USD), split history and FX (Yahoo mixed currencies on
  the ADR: Novo Nordisk's dividend yield showed 31%). Split confirmation uses only splits inside the years being looked at.

**Not in version 1 (maybe later):** a "company's real value vs market value" calculation and **hidden
assets** in the footnotes of annual reports (e.g. land booked at an old price). Lynch counts this as a separate type (`asset_play`) — that type is out of
scope in version 1. Buffett, after his early years, looks at the cash the business will produce, not at assets. Reading footnotes and valuing them
is hard and error-prone for an AI; it would make version 1 harder.

**Card format (decision: 2026-10-03; so an LLM and the code can read it easily):**

- Header: `ticker`, `company`, `exchange`, `country`, `sector`, `subsector`, `status`, `in_portfolio`, `lynch_type`, `grade`,
  `last_entry` (code updates these 5: `status`, `in_portfolio`, `lynch_type`, `grade`, `last_entry`), `opened` (first entry, never changes), `publish`.
- First line: a Lynch-style 2-sentence **story** (what it sells, where the money comes from).
- Every entry uses the same heading pattern: `## <date> · <record> · <who> [· <source>]` — records: `research` (agent 2),
  `fundamental` (agent 3), `note` (user; e.g. closing a warning). Entries are append-only.
- **Figures live only in the YAML data block inside the entry** (one source): ratios as `0.48` (no percent sign), marks
  as words (`good` / `mid` / `weak`), each measure has `decisive` and the source XBRL name; also `source` (report, period end,
  url, as-of date), `lynch_type`, `grade`, `price`, `warnings` (code, name, kind: `company_specific` / `general_risk`, status, quote,
  source page), `gaps`.
- Prose sits outside the blocks, under fixed subheadings: `### Summary` · `### Thesis` ·
  `### What changed`.
- `### Thesis` always has two parts: why it is owned (at most 3 points) and 3 things that would break the thesis. The heading stays short so code can find `### Thesis`.
  Since 2026-12-11 a first thesis starts with a `Moat:` line (and an `Evidence:` line when a quote was found) before the two parts (rule 55).
- Closing a warning: a user note entry (`## 2026-11-06 · note · user` → "U1 closed because …"); the agent reads it on the next
  run and does not reopen it unless the condition has changed.
- Sample skeleton: `BAGLAM.md` section 7 (the current skeleton).

**Quarterly updates — last 4 quarters (decision: 2026-10-04):** agent 3 reads every 10-Q as well as the 10-K. A single quarter is
noisy (seasons, one-offs), so at each new filing the measures are recomputed on the **last 4 quarters summed** (a rolling year,
"TTM"); balance-sheet figures come from the latest quarter. Multi-year averages keep the annual history, with the last 4 quarters as
the current year. **The last 4 quarters take the place of the annual report they overlap (decision: 2026-10-05):** totals,
averages and "previous year" never count the same months twice. SEC gives no separate Q4 and reports cash flow cumulatively (Q4 = year − 9 months; quarters by subtraction) — code
handles it. 20-F filers (ADRs) stay annual.

**When to consider selling (decision: 2026-10-04)** — never because the price fell; because the reason to own it is gone (Fisher:
"if you bought the right stock, the time to sell is almost never"). Every item is a "consider selling" alert; **the decision is mine.**

| # | Trigger | When | Who notices |
|---|---|---|---|
| 1 | The thesis broke (one of the card's "3 things that would break the thesis" happened) | any quarter → Telegram at once | agent 3 |
| 2 | Grade fell to `weak` | any quarter → Telegram at once | agent 3 |
| 3 | Grade `mid` for 2 quarters in a row (after `solid`) | 2 quarters | agent 3 |
| 4 | I realize I was wrong (I did not understand the business) | — | me |

**Sell suggestions come only from agent 3** (decision: 2026-10-04). Agent 4 never says "sell" — not on price, not on valuation, not
on the market filter.

**My rule for a crash:** *"I do not sell because the market fell. I consider selling only when agent 3's triggers break."* (In a
2008-like crash the portfolio can show about −45% on paper; selling at the bottom in panic would cost more than any filter saves.
The emergency fund and the gold exist so that I never have to sell stocks on a bad day.)

**Every sell suggestion comes with its evidence:** which measure or thesis point broke, from which filing, and the figures. If the
stock has an open `data_check` flag, the message says first: "check the figure before acting" (a wrongly read figure can produce a
wrong `weak`).

A single bad quarter is **not** a sell trigger; it is a "check now": the card is updated and the AI answers "why?" with a quote.

**Prototype and golden set (2026-10-03):** `ajanlar/analiz/prototip/` follows these rules; `altin_set.py` reruns the 10 companies —
10/10 as expected: `solid` Nvidia · `mid` Coca-Cola (borderline), Nike, Starbucks · `weak` Pfizer, Intel, Boeing, Snap, Dow, Rivian.
IFRS / 20-F works (Novo Nordisk). Details: `BAGLAM.md` section 9.

**Agent 3's AI parts — how phase 2 builds them (2026-10-06; written before the code, for my approval after the audit):**
1. **Excerpts, not whole filings.** Code picks the paragraphs of the filing that match the question's keywords (at most about
   12,000 characters per call) and sends only those; the quote check runs against the **whole** filing text. A quote shorter
   than 20 characters is not accepted (it proves nothing). Whitespace, curly quotes and dashes are normalised before the match.
2. **One "why?" call per analysis.** One item per ❌ measure and per flag; the answer is JSON: `answer`, `quote`, `kind`
   (`company_specific` / `general_risk`). An item whose quote is not found word for word is written as "no verified quote" and
   its answer is not shown as a fact.
3. **First thesis** when no earlier entry has one: at most 3 reasons to own it and exactly 3 things that would break it.
   **Thesis check** on later entries: `thesis_status` = `intact` / `broken` / `watch` (when unsure: `watch`), with the broken
   point and a quote. The thesis lives in the card's `### Thesis`; my `/thesis` corrections are notes and are given to the AI.
4. **Drop alert:** a `drop_alert` signal (`pending`) is answered from the latest filing (+ news when there is any: the web search
   comes with agent 2, phase 5, so until then the answer says "filing only"); news only ever says `watch`; then `done`.
5. **Sell suggestions only for stocks I hold** (`in_portfolio = yes`): thesis `broken`, grade fell to `weak`, or `mid` for 2
   entries in a row after `solid`. The audit (card 3) runs first; on a fail the suggestion is **held** (written on the card
   and in the message as held), never sent as advice. Without `--ai` there are no sell suggestions: the audit cannot run, and a suggestion is never sent unaudited.
6. **The auditor runs** on a stock's first card (cards 1 + 2), with an open `data_check` (1), before every sell suggestion (3),
   on `solid` ↔ `weak` (1 + 2), and on a random 1 in 5 routine updates (1 + 2). A fail: `unverified: yes` in the entry's data
   block, a line in the message, results in `audits`; figures are never changed.
7. **Money:** every call is a row in `ai_calls` (job, provider, model, tokens, dollars) — a new table (database version 4) so that
   `/spend` can show spend by provider; the dollars are also added to the job's `runs` row. Prices per million tokens are in
   `settings.yaml` (`pricing`); a model without a price is counted at the cautious default price and shown as "estimated" in `/spend`
   (item 17 below); OpenRouter's own cost figure is used when it sends one. A call is refused when the month's spend has reached `budget.ai_monthly_max_usd`.
8. **A refusal or an error of one provider** (no key, empty credit, rate limit, server error, safety refusal) moves the call to
   the next provider in the job's list; when all fail the job stops with the reasons (never the keys).
9. **Where AI runs:** `/analyze` always; `python -m agents.analysis KO --ai` and `--weekly --ai` on request (without `--ai` the
   numbers only, as in phase 1); a stock out of scope gets no AI.
10. **Missing-data message:** code fills the template (stock, figure, year, why, where to find it, how to answer); the cheap
    model may only make it plainer, and code rejects its text if a ticker, year or command is lost.
11. **`/model`:** a persistent override per job in the `settings` table (`model.<job>`), `default` clears it; a one-off
    `/analyze KO opus-5.5` uses an alias list (`settings.yaml` `model_aliases`) and changes nothing stored.

**Changes after the phase 2 audit (2026-10-06, my decisions):**
12. **No threshold in the audit result.** An audit is `pass` only when **every** item passes; `fail` when any item fails (the entry is
    marked `unverified`); otherwise `not_found` ("could not confirm": a note, no mark). An audit with no items is `not_found`.
13. **A sell suggestion is sent only when every audit behind it is `pass`** (figure audit, the sell audit, and the reading audit when
    it ran). Anything else holds it, and the message says why: the auditor disagrees (`fail`) · the auditor could not confirm
    (`not_found`) · the audit could not run (an error). The message names the filing the evidence comes from.
14. **A quote the auditor gives for a figure or a sell claim must contain a number** (a general sentence such as "in millions, except per
    share" proves nothing); every quote is still checked word for word against the filing.
15. **Excerpts keep the table rows** that carry the figures (a short line with a number is not dropped), so the figure audit can see
    the balance sheet.
16. **The auditor is never of the writer's model family** (Anthropic / DeepSeek / OpenAI; OpenRouter models count as their maker).
    `/model` refuses a choice that breaks it; at call time the models of the writer's family are skipped in the auditor's list, and
    if none is left the audit is "could not run" (so a sell suggestion is held).
17. **Money:** prices are in `settings.yaml` (`pricing`); a model without a price is counted at a cautious default price
    (`pricing.default`) and shown as "estimated" in `/spend`; a call that was billed but rejected (a refusal, an answer cut at the token
    limit) is logged too; `ping` and the auditor test set are logged as well. Every call keeps its stock (`ai_calls.stock_id`).
18. **Warning identity:** a warning is recognised by what it says with its amounts masked and its **years kept** (a new year's debt
    jump is a new warning); two warnings of the same shape in one entry are told apart by their full text; codes written by phase 1
    (no `key`) are not trusted. A closed warning stays closed only while its identity is the same.
19. **Records on a card:** `note` records are mine, except that agent 3 also writes a dated `note · agent_3` when it checks a drop alert.
20. **The strong-model test** records the model that really answered and does not fall back to another one (it stops instead).
21. **Without `--ai`** no AI call is made at all (the missing-data message is the plain template).

**After the first real-model run on the Air (2026-10-06, my decisions):**
22. **A figure that sits on several rows may be quoted as several rows**, separated by ` | `: every row is checked word for word against
    the filing (each at least 12 characters), and the whole quote must contain a number. (The auditor's correct "pass" was refused
    because liquid assets are three rows.) Everything else about quotes stays as it is.
23. **No "why?" question for a `borderline` flag** (it only says "within 10% of a threshold"; the models had nothing to explain and the
    call was wasted). The flag stays on the card.
24. **Prices come from Yahoo through the `yfinance` library** (replaces the plain HTTP calls: Yahoo answered HTTP 429 to scripts from three
    networks, while `yfinance`, which behaves like a browser, works). Same data as before: daily closes with dividends and splits, closed
    days only (an open day is skipped), market value in USD from Yahoo's own figure. `yfinance` is not an official API: if Yahoo
    tightens again, the library is updated.
25. **Open (later, not now):** the "why?" answer for a multi-year measure reads only the newest filing (often a 10-Q); the 10-K would
    explain more. It would cost more per analysis; decided after the 20-stock test.
26. **Equity stakes are not liquid assets — said to the auditor** (found in the second real run, 2026-10-06: the auditor failed Nvidia's
    liquid assets because "42.8 billion of marketable equity securities" were left out; that is our rule, not an error). Rule card 1 and the
    figure claim now say it: liquid assets = cash + short-term investments + marketable **debt** securities; marketable equity securities and
    stakes in other companies are left out on purpose. The auditor still fails a missing debt-securities part.
27. **A missing-figure row closes when the figure is found** (same run: Nvidia's old "Marketable securities, last 4 quarters" request was
    asked again, because the row from an earlier run on older data stayed open). Each analysis now closes the open rows of that stock whose
    figure it found (status `tag_added`) and the rows of a last-4-quarters period a newer one has replaced.

**After the GE + SBUX run on the Air (2026-10-06; the three P1 fixes, my request):**
28. **A figure claim says its period** — `(FY)` fiscal year, `(Q)` the 10-Q's period, `(BS)` a balance-sheet date, `(TTM)` the last
    4 quarters — and rule card 1 explains the codes. A `TTM` figure is a sum our code made and is in no filing: its note gives the
    parts (the last annual report + this year to date − the same period a year before) and the auditor checks the two year-to-date
    parts against the 10-Q; it never fails the total against a single column. (GE: a correct 9.8 bn of operating cash = 8.537 +
    5.018 − 3.755 was failed against the 6-month row of 5.0 bn, and the card was marked `unverified` by mistake.) Two GE cases were
    added to the auditor test set (a correct total → `pass`, a wrong year-to-date part → `fail`).
29. **A new stock gets its number before its AI parts run** (`ai_calls` is append-only, so a call cannot be linked later). Only with
    `--ai` and only for a stock we do not have yet; if a later step fails, it stays a `candidate` without a card and the next run
    writes the card. The missing-data message keeps its stock when it is about one stock (`NULL` when it covers several). (GE's 5
    calls had no stock.) Not changed: a renamed ticker (FB → META) still runs its AI parts before the rename, without a stock.
30. **Debt group `LongTermDebtAndCapitalLeaseObligations` + `DebtCurrent`** (GE's 10-Qs: 17.157 + 2.000 = 19.157 bn, the filing's
    borrowings), tried last, so it never replaces an earlier group. Tried on all 13 sample companies: it changes only GE (TTM 2026 and
    2020–2022); where another group is also complete it agrees within 1% (Boeing every year, GE 2023–2024). With it GE's debt measure
    is computed and its grade becomes `solid` on 2 of 3 decisive measures (capital return still not computed: GE reports no operating
    profit under our names), with the `data_check` "the grade rests on 2 of 3" — the grade rule as approved.
31. **Open (found while fixing 28):** the excerpts are cut at 12,000 characters by score, so a short table row (Nvidia's `Long-term debt
    32,366 7,469`) can fall out when the claim's words change; the claim keeps its old words for now. To revisit with the 20-stock test.

**Decisions after the second GE check (2026-10-06, mine; built 2026-10-07 in `main`, `ae02ac4`):**
32. **Liquid assets count only separate balance-sheet lines** (option A). A part with no line of its own — GE's ~1.0 bn of time
    deposits over 3 months inside "other current assets" — is not counted (SEC's data has no name for it). Rule card 1 must say it:
    never fail liquid assets for leaving such a part out.
33. **Restricted cash counts as liquid** (as the code does today through `CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents`;
    GE, SBUX). Rule card 1 must say it, so the auditor does not fail it.
34. **A sector change reaches an existing stock with a dated note on its card.** When `sector_overrides` (or the table) gives a
    stock another sector, the next analysis updates `stocks.sector` and the card header and appends a dated note
    ("Sector: Information Technology → Industrials (sector table / settings.yaml sector_overrides)"), written by `agent_3` so it is
    not read as my note in the thesis check (`card.change_sector`; never to `other`). `sector_overrides`: `GE: Industrials` (SIC 3600),
    `MMM: Industrials` (SIC 3841 → Health Care in the table). The header field `sector` joined fixed rule 3's code-updated fields.

**Found in the third GE look (2026-10-07, Hermes, read only; open, not built):**
35. **The figure audit cannot see GE's operating cash row.** GE labels it "Cash from (used for) operating activities" (5,018 / 3,755
    for the six months); our search term is only "net cash provided by operating activities", which GE's 10-Q never uses. So the
    row is not in the excerpts and the auditor answers `not_found` ("No operating cash flow amounts are provided in the excerpts").
    Fix to build: add GE's wording to the `op_cash` search terms (it helps every company that uses it), then check that the
    Nvidia debt-row test still passes (rule 31). The auditor test set does not catch this: its GE text uses our wording.
    Wider than one row (Hermes, 2026-10-07): in that audit (id 5) 6 of GE's 7 figures were `not_found`
    — revenue, net, op_cash, capex, shares, debt — so the figure audit confirms nothing for GE. Suspected
    (not proven): the 12,000-character excerpt picks the wrong paragraphs for GE's 10-Q (its labels
    differ; rule 31). To find the fix: try the excerpt choice on GE's real 10-Q text, not on the test set.
36. **A stale sentence in the thesis check.** GE's first thesis (written when debt could not be computed) says "Debt and interest
    cover could not be computed here"; the next check repeated it although debt is now computed (19.157 bn). Causes seen: the old
    thesis goes into the check as it is, and the NEW NUMBERS list shows `debt: not_computed (good, decisive)` (a measure with a mark
    but no single value). Half of the sentence is still true: interest cover is not computed. Fix to build: tell the model NEW
    NUMBERS are current where the thesis states an older figure; show a mark-only measure without `not_computed`. The thesis text
    on the card is never edited.
37. **Why GE's latest entry is `unverified` (answered, 2026-10-07):** the only `fail` was liquid assets — the auditor counted
    GE's 1.0 bn of time deposits inside 'other current assets' (the filing's 'sources of liquidity' 10.3 bn). Our 9.345 bn is
    right by our rule; the auditor was right by the old rule card. Rules 32–33 (ae02ac4) close it; the test-set case passes. The
    old entry keeps its mark (append-only); a new GE analysis should come out clean.
38. **A test fails by date:** `test_ask` (asked once, reminded a week later) writes "asked at" from the real clock but checks with a
    fixed day; it passed on 2026-10-06 and fails from 2026-10-07. A test fix only (no behaviour change).
39. **The reading audit was stricter than wanted once** (test set at ae02ac4, 13 of 14): a claim naming one of the two causes the
    quote gives was failed. Not a model change; if a real analysis shows the same, rule card 2 gets 'a shorter claim the quote
    does not contradict passes'.
40. **GE's statement rows still miss the excerpts (measured 2026-10-07, then stopped).** On GE's real 10-Q
    (accession 0000040545-26-000049, saved as `tests/fixtures/filings/GE_10Q.json.gz`, text from `html_to_text`),
    `figure_items()` for the last 4 quarters and the same excerpt choice as the figure audit (the search terms plus
    the claim's words, 12,000 characters) leave all eight rows out: total revenue $13,349, net income 4,276,
    "Cash from (used for) operating activities" 5,018, gross additions to property (666), the diluted share count
    1,047, short-term borrowings 2,000, long-term borrowings 17,157, and cash 9,345. Paragraphs scoring 3 or more
    fill the 12,000 characters (lowest score kept: 3); these rows score 2, and the share-count line scores 0.
    Adding GE's labels ("cash from (used for) operating activities", "short-term borrowings", "long-term borrowings",
    "additions to property, plant and equipment", "cash, cash equivalents and restricted cash") brought in only the
    cash row. The share count `1,047 1,040 1,071 1,063` is a line with no words, so no search term can select it,
    and its label "Total average equivalent shares" is 31 characters with no digit, which this choice drops.
    Nothing changed in the term list or in how excerpts are chosen. (Answered by rule 41.)
41. **The figure audit finds the statement rows by our figures' values (decision 2026-10-09, option A "by value").** Searching
    for the words of a label cannot work for every company (rule 40); our numbers are already known, so code looks for them.
    `shared.sec.filing.rows_with` finds the lines that print a figure — in millions, else in thousands, whole numbers only,
    never inside another number (2,000 is not 12,000 or 2,000.5), at least 3 digits. Table rows (at most 200 characters, two
    or more numbers) come before sentences, and a row where the figure is the first number (the current column) first; a
    sentence is used only when no table row holds the figure, cut around it. Each row brings its nearest period or date
    header (and the "Six Months Ended" line above a line of dates) and, for a row of bare numbers, its label line above.
    What is searched: the figure itself; for a last-4-quarters figure its two year-to-date parts (the total is printed
    nowhere); for liquid assets and debt the total and its parts; nothing for a figure I gave with `/data` or an assumed zero
    debt. The rows (at most `ai.row_chars` = 4,000 characters) come first in the prompt ("FILING ROWS THAT PRINT OUR
    FIGURES"); the paragraphs chosen by words fill the rest of the same 12,000. Rule card 1 says a row found by its number
    must still have the right label, column and unit. The reading and sell audits do not change.
    **Measured on the real 10-Qs:** GE 8 of 8 rows (was 0 of 8), about 2,400 characters; Nvidia every row with the right
    date headers, about 2,000. Net income is the Company's share (`NetIncomeLoss`, 4,273), so the right row is found, not the
    total with noncontrolling interests (4,276). GE's short-term borrowings come from the borrowings note ("Total short-term
    borrowings $ 2,000") rather than the balance sheet — the same figure and date. **Limit:** a figure that is wrong and
    printed nowhere is now `not_found` rather than `fail`; a wrong row taken (Boeing's current part only) is still seen by
    its label. **To check on the Air:** the test set, then GE again (most figure items should `pass`).
42. **A quote may span lines (decision 2026-10-09).** GE on the Air (rule 41 check): the auditor found and read all 7 rows right,
    but 5 came back "no verified quote" — it copied a rows-by-value block as given (header lines and the row, one under the
    other), and those lines are not next to each other in the filing, so the whole quote was not found. Now `filing.quote_ok`
    splits a quote at line breaks as well as at ` | `: every line must still appear word for word; a line of bare numbers
    (`2026 2025`, `(666) (535)`) may be short; one line must be a full quote (20 characters). A quote that is whole in the filing
    passes as before. **To check on the Air:** GE again — the figure items should `pass`. **Checked (2026-10-09):** 7 of 7 `pass`.

**The 20-stock acceptance test, round 1 (Air, Hermes, fresh `~/uat-data`, 2026-10-09; 1.59 $):** KO NVDA NKE SBUX PFE · INTC BA
SNAP DOW RIVN · GE PLTR NVO JPM V · MSFT COST MCD CAT TMO. The 10 trial-set grades all as expected; JPM out of scope (no AI call);
the auditor caught a real 16.9 bn error (Intel). Not passed yet — rules 43–47 fix what it found (my decision: 1–5 first); still
open: Novo's 20-F (its statements are in an exhibit, the primary document has none: 8 of 8 `not_found`), Boeing's debt 45,596
against the balance sheet's 45,900 (the `LongTermDebt` tag leaves 304 m out), Visa's share count (classes), an assumed zero debt
sent to the figure audit, Microsoft's figure items mostly `not_found` (cause not looked at yet), Caterpillar's own debt names
(asked through `missing_data`, accepted as a limit), Coca-Cola's short-term borrowings (332 against our commercial paper 250).
43. **Figures older than the newest filing get a warning (`stale_data`).** Coca-Cola's, Dow's and Visa's July 10-Qs were filed
    (2026-07-24 to 07-29) but none of their figures were in SEC's data by 2026-10-09, so all three were analysed on March / April
    figures without a word. Now `Facts.newer_filing` compares the newest 10-K / 10-Q / 20-F in the filing list with the data: when
    it is a different filing for a later period, the card gets `stale_data` ("figures end …; the 10-Q to … (filed …) is not in
    SEC's data yet"). It changes no grade; it is not asked "why?" (nothing in a filing explains it). The weekly check already
    waits for the figures of a new filing (`--weekly`), so this is for `/analyze` and the first card.
44. **Intel's short-term investments.** Intel reports its 16.9 bn short-term investments only as
    `AvailableForSaleSecuritiesDebtSecuritiesCurrent`; its `MarketableSecurities` (250 m) are marketable equity inside "Equity
    investments". With no short-term investments line, the current debt securities now count even when a plain
    `MarketableSecurities` is there, and that `MarketableSecurities` is then left out: Intel 13.1 → 29.7 bn (= the balance sheet's
    12,874 + 16,853). Every other sample company unchanged.
45. **Debt from the long-term line alone when no current portion is reported.** Rivian and McDonald's (2026) report only
    `LongTermDebtNoncurrent`; every group needed its current part too, so debt was "not found". A last group
    `LongTermDebtNoncurrent` alone is tried after all the others (if a current portion were reported, the first group would be
    complete and win); short-term borrowings are still added. Rivian 4.44 bn (the balance sheet's long-term debt). **Fixed the
    same day (round 2):** as a group among the others it was also a candidate beside the full group and gave Nike a false
    "debt candidates disagree: 7.9 / 5.9 bn"; it is now `DEBT_LAST_RESORT`, tried only when no group is complete.
46. **Rows by value also look for one decimal in millions.** Starbucks prints `3,449.8`, so rule 41 found none of its rows (7 of 8
    `not_found`); Nike's, Boeing's, Dow's and McDonald's share counts likely the same. `filing._shown` now also tries the
    one-decimal form in millions (never inside a longer number).
47. **The "why?" answer says only what its quote says, and the reading auditor knows our figures (decision 2026-10-09, option
    A).** The reading audit failed on all 15 stocks that had one: the writer was asked for two sentences with one quote and filled them
    with our figures (Nvidia: "8.5 → 33.4 bn, about 24.9 bn of new debt") and with facts from elsewhere in the filing (Coca-Cola's
    Nigeria sale); the auditor rightly failed what the quote did not show. Now the writer may give two sentences as the quote
    (` | `, each checked word for word by `quote_ok`) and must leave out anything the quote does not show, except the item's own
    figures; rule card 2 says the item's `what` holds our figures (checked by the figure audit), and repeating them or simple
    arithmetic on them is not a reason to fail — the reason given is what must be in the quote. Two test-set cases added (a pass and
    a fail). **To check:** the real auditor test set, then the 20 stocks again in a fresh folder.
48. **The thesis prompts say what each measure means (2026-10-09).** Reading the round 2 cards, the writer took `capital_return`
    for cash paid to shareholders (NVDA "a large share of earnings is returned to owners", KO). `_facts_block` now puts a short
    meaning next to each measure (`capital_return` — return on the capital invested in the business, not cash paid to
    shareholders; growth = per year; share count = total over 5 years). Rerun on the Air (fresh `~/uat4-data`): NVDA and KO now say
    "return on invested capital" and "share count down about 3% over 5 years".
49. **A maker with its own lending arm gets a `finance_arm` warning (my decision, 2026-10-16; idea from the old system, SD-W2-A1).**
    Deere, Caterpillar, Ford, GM and the like borrow mostly to lend to their customers, so the debt measures (`debt_years`,
    `debt`) read worse than the manufacturing business is. Nothing is recomputed and no figure is split (a split cannot be made
    honestly from the SEC tags). The tickers are a short hand-kept list, `settings.yaml` `finance_arm` (start: DE, CAT, F, GM, HOG,
    PCAR, CNH; add one when I meet one). The card gets the warning "the debt includes the finance arm …; check the figure by
    hand"; agent 3 asks no "why" question for it (nothing in the filing explains a list), a sell suggestion carries the "check the
    figure before acting" line while it is open, and `/closewarning` closes it once I have looked.
50. **A balance-sheet line named only `Cash` counts as cash (2026-11-01).** The Sunday summary of 2026-11-01 asked me for five
    Schlumberger (SLB) cash figures (2021–2024 and the last 4 quarters) that SEC does have: SLB tags its line as the bare `Cash`
    (its short-term investments are a line of their own). `Cash` is now the last name of the `cash` list, tried only when the two
    names before it are missing, so no company that has them changes. On SLB's real data: liquid assets 2024 = 4.669 bn (Cash
    3.544 + short-term investments 1.125), grade `unclear` → `mid`. Checked the same day and **not** a gap of ours: SLB stopped
    reporting an operating-income line after Q1 2024; ConocoPhillips' capex after 2022 and Valero's after 2024 are under their own
    company tags, which SEC's standard data does not carry; COP's and VLO's quarterly reports do not tag stock pay. Those requests
    stay (a figure SEC's data does not have is asked from me, never counted as zero). An open request closes by itself at the next
    analysis that finds the figure.
51. **An approximate operating profit is not asked (my approval, 2026-11-01).** When a company prints no operating line, agent 3
    already uses pre-tax − net interest (interest income − interest expense when no net line), labelled "approximate" on the card.
    The ledger used to ask me for every year without the printed line as soon as one year had no value at all (SLB: 2024 was asked
    although its approximate 6.01 bn was on the card). Now only the years with no value are asked. Checked on 34 stocks with live
    SEC data before merging: only SLB changes (the 2024 question goes; the last-4-quarters question stays, SLB's 10-Qs tag no
    interest income); no grade or measure changes.
52. **The Wednesday message: open items (my approval of the sample, 2026-11-01).** The Sunday summary was too long and was cut. Now: Sunday
    = the analysis, with one line "Open items: N"; **Wednesday 20:00 = `python -m shared.open_items`**, code only, read from the database:
    my holdings, then the stocks I watch, then candidates (a question about a candidate I do not watch drops after 4 weeks, or at
    once when I write "archive TICKER"), then tags that wait for me (all of them, with the reason), documents wanted for non-US
    companies, unclear grades, archive reminders, and "Resolved since last time" (compared with the list saved the week before in
    `Weekly/<day>-open-items.json`). "Nothing open" is sent too. **Messages are not cut any more** (`notify.message(..., cut=False)`):
    Hermes delivers a long one as several messages with (n/N) labels; the whole text is also saved in Drive. Commands in it are written
    without the slash. Agent 3's Sunday run no longer sends the missing-figure request (`weekly(ask_missing=False)`; the one-time ask on
    `analyze` stays). Deviation from the sample, for me to check: the watched stocks have their own section, and "drop COP" is the
    existing `archive COP` (no new command).
53. **A repeated "yes" writes nothing; a non-JSON SEC answer is an SEC error (my approval, 2026-11-07; security audit T3 b/c and T4).**
    `bought` / `sold`: the same trade (kind, ticker, date, quantity, price, fee) recorded in the last 10 minutes and not undone is refused
    as a repeat; two real identical trades: add the word `again` at the end. `data`: the same value for the same stock, figure and
    period as the latest user row is refused ("Already entered"); a different value is a correction and is written. The SEC client
    turns an answer that is not JSON (an HTML page with status 200, a cut download) into `SecError`. Not done (my decision): a company
    identity check on `companyfacts` (the URL already names the CIK) · the 3-hour rule for a killed job's `running` row stays as it is.
54. **Longer model answers (my decision, 2026-11-11).** DeepSeek V4 Pro (a thinking model; its thinking counts against the limit)
    was cut at 16,000 tokens on NEM's thesis and audit and on two bulletin drafts, and the fallbacks answered 401. `ai.max_tokens`
    64,000 (the default for every call that names no limit: strong, auditor, the bulletin's translation, `search`), the bulletin
    writer 64,000, `ai.timeout_s` 1,200 s. DeepSeek's own page lists 384K as the maximum output. Only used tokens are billed; a
    cut call was billed and gave nothing. Calls with their own smaller limit (sentence, companies, tags, reading, news) unchanged.
    The code's models stay DeepSeek-first (my API key); Hermes' chat runs on my ChatGPT subscription (separate, not the code).
55. **The moat in the first thesis (B1 + B2, my approval of 2026-12-11; roadmap 10.6).** The thesis call also returns the moat:
    customer and kind from fixed lists (`GLOSSARY.md`), one sentence why a rival cannot easily take the customers, and a word-for-word
    quote. Code checks the quote (`filing.quote_ok`) and the figures: `shown` = quote found and capital return `good` (or operating
    margin and margin stability both `good`) · `claimed` = quote found, figures do not agree (one info line on the card and in the
    message) · `none` = kind `none` or no quote found. The moat is one more item of the reading audit; a failed moat item only turns
    the moat into `none` (it never marks the entry `unverified` and never holds a sell suggestion). At least one of the 3 breaks says
    how the moat could wear away, with a measurable sign where possible. The moat never changes the grade. It goes to the card (a
    `Moat:` line under `### Thesis` and `moat:` in the data block) and to `card_entries` (`moat_customer`, `moat_kind`,
    `moat_status`; database version 14). Asked only when a first thesis is written (and later in the card reviews); a thesis check
    does not ask it again. Cards written before keep their old thesis until their review.
    **The moat from the annual report (my decision, 2026-12-13):** the live trial found no quote for KO or IBM, because the
    newest filing was a 10-Q and a 10-Q has no business or competition section. So when a first thesis is written on a 10-Q, the
    last annual report (10-K / 20-F / 40-F, not an amendment) is fetched too and its moat paragraphs go into the same call. The
    figures still come from the newest filing. The quote is looked for in the newest filing first, then in the annual report; a
    quote found there is marked on the card (`Evidence (10-K <date>)`, `moat.source`) and the auditor checks the moat item against
    that report in a call of its own. If the annual report cannot be fetched, the moat is read from the 10-Q as before (one note).
56. **Capital intensity (A4, my approval of 2026-12-13; roadmap 10.6).** Agent 3 adds one more measure, `capital_intensity`:
    capital spending ÷ revenue in the latest year (the same `capex` and `revenue` figures as the other measures) and its change
    in percentage points against 3 years earlier (the same year revenue growth starts from). Capital spending ÷ operating cash is
    written in its note. It is **information only**: no `good` / `mid` / `weak` mark, never decisive, never in the grade, because
    sectors differ too much for one threshold (a utility near 30% is normal, software near 3%). Not computed (never zero) when
    capital spending or revenue is missing or revenue ≤ 0; no direction with fewer than 4 years. **The warning:** when the ratio
    rose **5 points or more** in 3 years, the flag `capex_rising` is raised; like every open flag the AI explains it with a quote
    from the filing, and it shows on the card, in the analysis message and in the Sunday summary. The card's data block carries
    `capital_intensity` (`value`, `change_3y_points`, `note`, no mark); the thesis prompt sees it with what it means. No database
    change (the figures are already in `financials`). Decision Desk's Ajan page later (10.6). On the saved test set no stock rises
    5 points (Intel and Rivian fell).

57. **An unanswered sell suggestion (D3, my approval of 2026-12-13; roadmap 10.6).** A sell suggestion from agent 3 that passed
    its audits (`sent`) on a stock I hold opens a question (table `sell_questions`, database version 15); a suggestion the auditor
    held back is not asked. One question per stock at a time: the same trigger again keeps it, a new trigger replaces it. The
    Wednesday message asks it first, every week, until I answer: **sold** (the question closes when the position reaches 0; a
    partial sale keeps it open; the undo of that sale opens it again) or **`keep KO 6 <reason>`** ("not selling, because …"; 1 to
    24 months): a dated note on the card and a `card_entries` note, and the question leaves the message until that date, then
    comes back with my reason under it (`/undo` asks it again at once). It also closes by itself when a later analysis shows the
    trigger is gone (`grade_weak`: the grade is `mid` or `solid` again · `mid_after_solid`: `solid` again · `thesis_broken`: the
    thesis check says `intact`); an unknown value keeps it. Suggestions made before D3 lived only on the card: a one-time
    `python -m shared.sell_questions --backfill` opens a question for a held stock whose newest sent suggestion still holds.
    Never on Decision Desk (the portfolio stays out of the export). **The Wednesday message, redesigned with it:** the title
    `WEDNESDAY · <day> · N things wait for you`, one line with the count of each kind, then the blocks sell suggestions → figures
    SEC does not have (my holdings, watched, candidates) → names to match (waiting tags) → other; each block names its command
    once; "Resolved since last time" moves to the end and also names how a sell question ended.
58. **The moat quote the auditor rejected stays on the card (2026-12-13, the batch after D3).** When the auditor says the moat quote
    does not show the moat, the moat stays `none` (rule 55), and the card also keeps the quote (`rejected_quote`, its
    `rejected_source`) and the auditor's reason (`rejected_reason`); the thesis text shows them on one line.
59. **The Wednesday figure list, grouped by stock (2026-12-13).** A stock with one missing figure keeps its one line; a stock with
    several gets one head line with one `data` command as an example and one line per figure with its years.
60. **A second look when I buy (E3, 2026-12-13).** The `bought` preview shows the card's grade and Lynch type, the price-line
    verdicts and the open warnings (warnings I closed are left out), or "no analysis on the card yet". It blocks nothing.
61. **Capital return on tangible capital (A1, 2026-12-13).** Beside measure 4, `capital_return_tangible`: the same formula with
    goodwill and other intangibles taken out of the capital (the total intangibles line, else indefinite + finite). Information
    only: no mark, never decisive, never in the grade. The four new figures go to `financials` (no database change).
62. **Debt: the current side checked against the balance sheet (2026-12-13; the auditor's IBM and KO disputes).** When debt is a
    long-term + current pair, the current side (current portion, commercial paper, short-term borrowings) is checked against
    `DebtCurrent`. More than 1% apart: the long-term part + `DebtCurrent` is used and the card's debt note says why (IBM's
    short-term borrowings were counted twice; a short current side is filled). Some old figures move (PFE 2020, Intel 2022).
    Without `DebtCurrent` (IBM, live trial 2026-12-13): when the short-term borrowings are at least the current part and within
    1% of it, they already hold it, and the current part is not added again (IBM TTM 70.8 → 63.8 bn, the filing's total).
    `python -m agents.analysis.figurecheck KO IBM` prints, read only, our net profit and debt next to every debt-like and
    net-profit tag SEC holds, to settle a dispute.
63. **The FCF-yield thresholds follow the US 10-year yield (C1, 2026-12-13).** Attractive at the 10Y + 1 point or more, fair at the
    10Y − 2 points or more (never below 0), else expensive; without a 10Y figure the old 5% / 2%. The 10Y is the latest stored
    `^TNX` close. The card's data block names the thresholds and the 10Y's date (`price.fcf_thresholds`); the new-money ranking
    uses the 10Y of that week. The grade does not change; the 4-week "expensive" signal (FCF yield below 1%) is unchanged.
64. **A sector above 30% of the stock value (E1, 2026-12-13).** The portfolio block names each such sector with its tickers:
    "Not a sell signal. Your call." Text only, no signal; a stock with no sector is left out.
65. **How the system is judged (F1 + F2, 2026-12-13).** The weekly portfolio block keeps value and weights; `/portfolio` keeps the
    SPY / gold line. **The first Sunday of each month** the summary adds the comparison: the dollar bucket against SPY and against
    US inflation (the same money on the same days, like the SPY shadow), the BES TL total from its first entry to the last entry with a matching TÜFE month
    against TÜFE over the same months (payments are inside the BES total), the months among the last 12 when SPY fell, "month N of
    60" since my first buy with the rule written in advance, and the context line. **The first Sunday of January** adds the year
    before: SPY (dividends in), gold, BIST 100 in $, USD/TRY, bitcoin, TÜFE and US inflation (latest month of the year against the same month a year earlier). Data:
    US CPI from FRED (`CPIAUCNS`, no key; a second try with a longer wait, then the same index from BLS `CUUR0000SA0`) and
    TÜFE from EVDS 3 (`TP.TUKFIY2025.GENEL`, key `EVDS_API_KEY` in the `key` header), one row a month in `prices` (`US_CPI`,
    `TR_TUFE`), fetched by the nightly job; `XU100.IS` and `BTC-USD` join the job; they and `TRY=X` get 2 years while last
    year's closing day is missing. A holding with no recent close is never counted as $0: the block names it and shows no
    value, return or comparison (live trial 2026-12-13).
    **Option B:** Show the actual dates. Compare two distinct BES months with an index at both ends. For US inflation,
    replay holdings and flows through the latest stored CPI month, requiring an index in every cash-flow month.
    Later trades only enter the current view. Keep the 10-day close limit for holdings, benchmarks and year-end prices.
    An incomplete stock snapshot keeps the week but leaves the stock sum and return empty. No portfolio weights, sector
    concentration or new-money order on partial values. Never use a partial sum as the next week's base.
    `python -m shared.prices --inflation` fetches and prints now; `python -m agents.portfolio.compare --day D [--force]` prints
    the blocks, read only. Never on Decision Desk.

**When agent 3's acceptance test counts as passed (my decision, 2026-10-09).** Each round of real data finds a few new small
cases, so without a line the polishing never ends and the next agents wait (fixed rule 5). Round 2 (fresh `~/uat3-data`, the
auditor Sonnet 5.5) passes when all four hold:
1. The 10 trial-set grades are as expected (`solid` KO, NVDA · `mid` NKE, SBUX · `weak` PFE, INTC, BA, SNAP, DOW, RIVN).
2. No liquid-assets or debt figure is off by more than 5% from the balance sheet.
3. Every card marked `unverified` is marked for a real reason (the auditor is right), not a false alarm.
4. The out-of-scope path works (JPM: `bank`, no AI call).
Everything else found goes to the "known small items" list below and does not hold agent 3: it is done later, when there is
time. Then agent 3 is closed and phase 3 (Portfolio, code only) starts.
**Known small items (do not hold agent 3):** Novo's 20-F statements are in an exhibit (figure audit `not_found`) · Boeing's
debt 45,596 against the balance sheet's 45,900 (0.7%) · Coca-Cola's short-term borrowings 332 against our commercial paper 250 ·
Visa's share count (classes) · an assumed zero debt sent to the figure audit (PLTR `not_found`) · Caterpillar's own debt names
(asked through `missing_data`; round 2: the current debt still missing) · Microsoft's figure items mostly `not_found` (rounds 1 and 2) · Starbucks' liquid quote not found word
for word (round 2) · the writer still adds a figure its quote lacks now and then (NKE, DOW, RIVN, COST in round 2: the auditor fails
them, rightly).

**Round 2 result (2026-10-09, the Air, `~/uat3-data`, 20 stocks, 1.44 $): passed.** (1) the 10 trial-set grades as expected;
(2) no liquid / debt figure off by more than 5% (McDonald's debt now 39.9 bn, Intel's liquid 29.7 bn, Rivian's debt 4.4 bn);
(3) 4 cards `unverified` (NKE, DOW, RIVN, COST), each because the writer added a figure its quote lacks — the auditor is right;
(4) JPM `bank`, no AI call. A Sonnet audit takes ~30 s a stock (round 1: 1–5 min). 3 cards read (NVDA, KO, COST): clear; one
meaning error fixed (rule 48). **Agent 3 closed (my decision, 2026-10-09); phase 3 (Portfolio) next.**

**Open (agent 3):** a third external review is still running. (The AI auditor is decided — below, "AI auditor".)

### Agent 4 (Portfolio) rules (decision: 2026-10-04; renamed from "Technical" the same day)

**Why the role changed:** the backtests (`BAGLAM.md` section 3) show that buying and selling single stocks on technical signals
loses. Daily 5-8-13 lagged buy-and-hold in 24 of 24 stocks; a market filter with short averages loses money; a stock's own trend
exit sells quality companies on every dip and buys them back late. The way to get **more shares** is not to sell and buy back,
but to **send the new monthly money to a quality stock while it is down**. So agent 4 is not a trading signal. It is the only
agent that looks at **my money**, not at companies: what I bought, what it is worth, whether my picks beat SPY and gold, how far
total wealth is from the goal, and where the new money could go. It runs weekly (Sunday), with the Friday close and the last 4
quarters' figures.

**Code only, no AI.** Every figure is arithmetic; the only data is free Yahoo data. The AI around it is decided elsewhere: Hermes
turns my message into a command (section 10.2), and agent 3 answers the drop-alert check (rule 6).

**All figures in USD.** Nothing is converted to TL (the lira's fall would look like a gain). Only my TL entries (gold
purchases, BES) are converted: TL → USD at that day's rate.

**Prices every night:** agent 4 reads `prices`, filled at 03:00 Turkey time (UTC+3, after the US close) by the shared price job
(section 5) with the previous day's closes — my stocks, the green list, SPY, gold, USD/TRY. The Sunday summary uses Friday's
close; `/portfolio` uses the latest close.

1. **Ledger (`holdings`):** one row per event, append-only — `buy` and `sell` from my commands (`/bought`, `/sold`); `dividend`
   and `split` added by code. Positions (quantity, average cost) are computed from the rows. The ledger starts empty (on
   2026-10-04 I hold no stocks).
   - **Dividends:** Yahoo's dividend history × the quantity I held on the ex-date × (1 − withholding). Withholding is one setting
     in `settings.yaml` (20%, user-confirmed; checked once against the Midas statement).
   - **Splits:** from Yahoo's split history; code adjusts the quantity and tells me ("NVDA split 10:1 — your 10 shares are now
     100; check it in Midas"). No drop alert in a split week (section 3, "AI auditor").
2. **Value and weights (weekly):** each holding's value, its weight in the **stock portfolio** (gold and BES not included), and
   its gain / loss in $ and %; the stock portfolio's total.
3. **Benchmark — shadow portfolios (weekly):** every money movement is copied on the same day, for the same dollars, into a
   **SPY shadow** and a **gold shadow**: a buy puts money in; a sale or a dividend takes money out. Cash waiting at the broker
   is not counted (simple first).
   - For me and for each shadow: **put in**, **got back** (sales + dividends), **value now**, and the return.
   - **Return:** for the first 12 months only the total return (%), because a short gain turned into a yearly figure misleads
     (+1% in one week ≈ +68% a year). After 12 months, also the yearly return that counts every buy (`xirr`).
   - SPY uses Yahoo's adjusted close (dividends reinvested; a small advantage for the shadow, whose dividends are not taxed);
     gold uses the gold price in USD.
   - Information only: it shows whether my picks add anything over SPY and gold. It never moves money.
4. **Total wealth (`total_wealth`):** stocks (from the ledger) + gold + BES, and its share of the goal (a setting in
   `settings.yaml`: 800,000 $). I enter each gold purchase and, once a month, my BES payment and BES total; each entry is a new
   dated row in `other_assets` (append-only).
   - **Gold:** `/gold 1 4689` = 1 gram bought at 4,689 TL a gram (a sale: minus grams). What I put in = the sum of my purchases
     (TL → USD at that day's rate); value now = my grams × the gold price per gram in USD (Yahoo's ounce price ÷ 31.1035; the
     ticker is checked when coding). This is the world price; a bank sells a gram a few percent higher, so a fresh purchase
     shows a small loss — the bank's spread, a real cost.
   - **BES:** `/bes 8670 245000` = this month's payment and the total shown in the BES app (TL). Value now = the latest total
     (TL → USD at that day's rate). Fund switches inside BES are not entered; the total already includes them, the returns and
     the company and state contributions. Each month is a new row; nothing is overwritten. The latest total is the value now;
     the rows are the history (gain = latest total − first total − payments since). Several BES accounts: one row with their sum.
   - Emergency cash is not counted (user-confirmed).
5. **Where the new money could go (weekly, user-confirmed; was monthly — same work, no extra cost):** it ranks the green-list stocks — down from
   their high + thesis intact + a fair price line come first. Message: "this month's money could go to …". It never buys. A stock
   that is already above **25%** of the stock portfolio gets no new money (the portfolio rebalances itself with new money, no
   selling, no tax); being above 25% is fine and triggers no sell alert (Lynch: do not cut the flowers). **A stock skipped only
   because of the 25% rule is not dropped silently:** the summary lists it under "Not suggested (25% rule)" with the rank it would
   have had and its weight — "Not a sell signal. Your call." (`weight_cap`).
6. **Drop alert:** a stock I hold falls **20%** from its highest weekly close of the last 52 weeks → Telegram, and agent 3 runs a
   "did the fundamentals break?" check at once. Filings are slower than the price, so the check reads **the latest filing and the
   latest news** (agent 1's `articles` for that stock + a short web search: e.g. "sales are slowing", "management cut its outlook").
   The answer: "thesis intact, the drop is the market" or "thesis point 2 broke" or "news says watch: …". News can only say "watch";
   a sell suggestion still needs agent 3's filing-based triggers. It never says "sell".
7. **Valuation watch:** PEG > 3 **or** free-cash-flow yield < 1% for **4 weeks in a row** → information only ("expensive for now") and
   the stock goes to the back of the queue for new money. **No sell suggestion.** Weekly figures live in the database, not in
   the card; the card gets a dated note only when an alert fires.
8. **Market filter: not used in version 1** (decision: 2026-10-04 — option A, no insurance). Tests (`BAGLAM.md` section 3): an
   S&P 500 average of about 21–55 weeks (40 in the middle) roughly halves the largest drop but costs return; with monthly buying,
   "new money waits" protects almost nothing, "sell half" costs about 4 points a year, "sell all" about 7–8. Later idea (not now):
   **shrink, do not sell** the portfolio on a macro reason (e.g. rising interest rates) — to be discussed later.
9. **No sell signals at all from agent 4** — no per-stock technical signal, no market-filter selling. Selling is suggested only by
   agent 3's triggers (above); the decision is mine.

**Storage (SQLite):** `holdings` (the ledger) · `prices` (daily closes: my stocks, the green list, SPY, gold, USD/TRY) ·
`signals` (`new_money_rank`, `weight_cap`, `drop_alert`, `expensive`) · `other_assets` (my gold / BES entries) · `snapshots`
(one row per week: stock value, put in, got back, return, SPY shadow, gold shadow, gold, BES, `total_wealth`, share of the
goal — the frozen weekly history).

**Output:** the portfolio block of the Sunday summary; the same on demand with `/portfolio`. Example (made-up figures):

```text
PORTFOLIO — week ending 2026-11-06
Value $14,820 · week +1.2% · put in $13,000 · got back $40 (dividends)
Return so far: +14.3%   (yearly figure after 12 months)
Same money, same days → SPY $14,310 (+10.4%) · Gold $13,650 (+5.3%)
You vs SPY: +$510
Weights: NVDA 31% · V 22% · KO 18% · COST 15% · RIO 14%
Drop alerts: none · Expensive 4 weeks: NVDA (PEG 3.4)
New money: 1) V  2) COST
Not suggested (25% rule): NVDA — would rank 1st, 31% of the stock portfolio. Not a sell signal. Your call.
Total wealth: stocks $14.8k + gold 52 g $6.8k + BES $5.3k = $26.9k · 3.4% of $800k
```

**Test:** a hand-checked ledger (two buys, a sale, a dividend, a split) gives the same value, weights, shadow values and return
as a spreadsheet.

**How phase 3 builds it (2026-10-09; my decisions marked):**
- **New-money order (my decision):** 3 conditions are counted — below the 52-week high (weekly closes) · the latest thesis
  `intact` · the price line not `expensive` (PEG and FCF yield moved with the Friday close; at least one computed). More
  conditions first; on a tie the bigger fall from the high first; a stock expensive 4 weeks in a row last.
- **A shadow may go below zero (my decision):** a sale that takes out more than the shadow holds makes it negative — same money,
  same days; the block says why.
- **Drop alert once per fall (my decision):** no new alert for a stock until it makes a new 52-week high.
- Build choices: the weekly run uses the Friday before the run day (Sunday → that Friday; a run on Friday uses the Friday before) ·
  a week already recorded writes nothing again (snapshots are frozen) · dividends: shares held before the ex-date; the ex-date is
  the ledger date · the code's dividend and split rows are worked out again each week, a stale one is marked `void` and the right
  one added (e.g. after a back-dated or cancelled buy) · splits: a stored close from before a split is turned into today's shares
  when it was stored on or before the split day (Yahoo adjusts later fetches itself) · the SPY shadow uses a total-return index
  from each stored day's close and dividend (the stored adjusted close mixes bases from different nights) · the valuation watch
  moves the latest card entry's PEG and FCF yield with the price (weekly rows in `valuations`) · gold sales cannot exceed my grams;
  BES is valued at the rate of its entry day · "are you sure?" is a ⚠ line in the preview; nothing changes until my `yes` · a buy
  of a stock not in `stocks` is refused (`/watch` first) · `/undo` of a buy a later sale needs is refused (undo the sale first).

### AI auditor (decision: 2026-10-04)

**What it prevents** — the errors we actually met: a wrong figure (Coca-Cola's short-term investments, Boeing's debt), a wrong
reading (the old system's NET: a general legal risk sentence taken as a real case), an invented quote.

**One auditor, used only where an error is expensive.** It is not a running agent but a check step called inside agents 2 and 3.
Free code checks come first; the auditor is the second line. **It never produces or fixes figures** (the AI does not produce figures).

| Stop | Error and its cost | Who checks |
|---|---|---|
| Agent 1 (Eye) | a tag mapped to the wrong company (medium) · a poorly translated sentence (low) | **code:** the ticker exists in SEC's company list and the name is close; otherwise the mapping waits and the Sunday summary asks me · the sentence: no audit |
| 1B Counter | — (pure code) | tests |
| **Agent 2 (Research)** | an invented or misread **serious negative event** forces news-flow to 0 (medium) | **code + AI auditor** (only these events) |
| **Agent 3 (Analysis)** | a wrong figure, a wrong reading, an invented quote → a wrong grade, **a wrong sell suggestion** (high) | **code + AI auditor** (the main place) |
| Agent 4 (Portfolio) | a split shows as a fake −50% drop (low) | **code:** no drop alert in a week with a split in Yahoo's history |
| Hermes commands | a message misunderstood ("15" vs "50") (medium) | **me** (every change asks for confirmation) + **code:** `/sold` cannot exceed what I hold; `/bought` / `/sold` price more than 20% from that day's close → "are you sure?"; an unknown ticker is refused |

**Shared engine, one rule card per place.** Shared: the model, the output format (for each item **pass / fail / not_found** + a
quote + a reason), logging and cost, "check only, never produce figures". Per place a short **rule card** file (task, inputs,
numbered checklist, known traps, pass criterion, what happens on a fail), read as the AI instruction on every run; full texts are
written with agent 3's code (under `shared/auditor/`). Four cards:

1. **Agent 3 — figure audit.** Input: the ~10 main figures code took from SEC (revenue, operating profit, operating cash, capex,
   cash, short-term investments, marketable securities, debt, share count, net profit — each with its XBRL name and period) + the
   filing's main tables. Checklist: find each figure and quote its row · same unit (thousands / millions) · same period (year, last 4
   quarters, 9 months) · liquid assets = cash + short-term investments + marketable securities — any part code missed? · debt =
   long-term + current portion + short-term — any part missed or counted twice? · share count diluted average, after splits?
   Known traps: Coca-Cola short-term investments under another name · Boeing only the current part of debt · Pfizer 2020 a single
   item in `LongTermDebt`. Pass: difference under 1% or rounding only.
2. **Agent 3 — reading audit.** Input: Sonnet's "why?" answers, warnings and quotes. Code first checks every quote appears verbatim
   in the filing (catches invented quotes for free); then the auditor: does the quote really support the claim? general risk
   sentence or company-specific event? (the NET lesson).
3. **Agent 3 — sell-suggestion audit.** Input: the "consider selling" suggestion and its trigger. Have the figures behind it passed
   card 1 and the claims card 2? If the thesis broke, is the evidence really in the filing / news?
4. **Agent 2 — serious-negative event audit.** Input: the event, its source link, its quote. Code first checks the quote is in that
   source; then: is it really about this company? within the last 12 months? company-specific, not a general risk sentence? Not
   confirmed → the event is not counted and a note is written. Tone labels and positive events are not audited (cheap errors; the
   score is only a ranking).

**When agent 3's auditor runs:** a stock's **first card** (cards 1 + 2) · a `data_check` flag is open (1) · **before every sell
suggestion** (3) · a big grade change, `solid` ↔ `weak` (1 + 2) · a **random 1 in 5** routine quarterly update (1 + 2, to measure
the error rate).

**On a fail:** the card gets an **`unverified`** mark, Telegram gets "the auditor disagrees: …"; a sell suggestion is **held back**;
the figure is not changed; the decision is mine.

**Model:** **DeepSeek V4 Pro**, fallback **GPT-6 Sol** (section 10.1). The auditor must come from a **different model family** than
the writer (Claude Sonnet 5.5): a model checking its own writing tends to share its blind spots. Cost about 0.01 $ per audit — a few
cents a month. **Changed (my decision, 2026-10-09):** every AI part of agent 3, the auditor included, runs Claude Sonnet 5.5 high
first, then DeepSeek V4 Pro, then GPT-6 Sol high; the "different family" rule is dropped (code and `/model` no longer enforce it).
The known cost: the auditor may share the writer's blind spots; the code's word-for-word quote check is unchanged.

**Living checklists:** every new kind of error found (acceptance test, my checks, a big review) is added to the relevant card's
"known traps", like the synonym ledger.

**An error test set per card** (like the golden set): card 1 — the old prototype's wrong figures (Coca-Cola and Nvidia liquid
assets, Boeing debt, Pfizer 2020 debt); card 2 — a fake claim that turns a general risk sentence into a case (NET) and an invented
quote; card 4 — another company's news and a 3-year-old event. Rerun after every card change. This is also the test of "is DeepSeek
V4 Pro enough?"; if it misses, switch to GPT-6 Sol.

**Big review every 6 months** (started by me, not automatic): the rules and the golden set are reviewed by one or two strong
outside models, like the external review of 2026-10-03 (`docs/archive/reviews/`) — the most valuable check of this round.

### Morning bulletin (decision: 2026-10-28)

**Why:** I want to read the news every morning, and I want a source that keeps working when the site owner travels for 2–3 weeks and
writes nothing. Lynch's view: daily news is mostly noise, so the bulletin is **information only** — what happened, with numbers and
sources — not a signal. How it is built: `docs/BULLETIN_PLAN.md`.

1. **When:** weekdays at **08:15** (Turkey time) on Telegram. No weekend bulletin; Monday's covers the weekend (the window is "since
   the last bulletin").
2. **Length and form:** readable in 5 minutes, short items ("hap bilgi"), a fixed template (`BULLETIN_PLAN.md` section 2, approved by
   me): figures → today's 3 items → calendar → macro → my stocks → interests → sources. Several Telegram messages are fine (up to 7).
3. **Language:** all work, searches, prompts and stored text in **English** (section 10.1 stays); **only the bulletin I receive is
   Turkish**. This is the one exception to "all system output in English".
4. **Neutral, always:** the bulletin never adds its own view. An opinion appears only with its owner ("According to Macquarie …").
   No price targets, analyst ratings, intraday moves or advice. A view from the model only when I ask for it (the `search` command).
5. **Figures (last close, code only):** S&P 500, Nasdaq, US 10Y, Japan 10Y, gold, Brent, DXY, USDJPY, EURJPY, CHFJPY — each with
   the **1-month change** (the one that matters to me) and the day change; yields in basis points.
6. **Sources:** first what the system already has — the Eye's posts from both sites (macro, markets, companies), the cards, SEC, the
   nightly prices; then a few **DeepSeek web searches** (one per stock I hold or watch, one per interest topic). Interests: what sets
   the market's direction (oil, the dollar, rates, central banks, inflation) and AI with its infrastructure (semiconductors, memory /
   HBM, optical parts, data centres, power).
7. **Three additions (my yes, 2026-10-28):** (a) **thesis tag** — a news item that touches one of a card's 3 "things that would break
   the thesis" is marked with that sentence; it is a match, not a judgement, and changes nothing on the card · (b) **number check** —
   code checks that every number in an item is in its sources and that the Turkish text has the English numbers; a failure is marked
   ⚠ · (c) **my stocks' calendar** — earnings dates (📌) and new SEC filings (10-K / 10-Q / 8-K) as one line each.
8. **The bulletin changes nothing:** no card entry, score, signal or state. Agent 1's daily output still does not go to Telegram by
   itself; the bulletin is the one daily message.
9. **On demand:** I can ask for a web search at any time in plain words ("ara: …"); the answer comes with its sources.
10. **Budget:** about 2–3 $ a month for the bulletin (DeepSeek), inside the 25–30 $ limit.
11. **Dragonomi (same day):** it is added now; I want its macro and market posts (China, US, war, inflation), not China stocks in
    agents 2 and 3. The cookie comes **by the login link** ("Yol B"): I ask the site for a sign-in link on my phone, do not open it,
    and send it to Hermes; a helper opens it once on the Air and writes the cookie into `.env` without showing it. A used link is
    worthless, so "the cookie never passes through Telegram" still holds. If the site does not sign in by a plain link: the cookie by
    hand at home.
12. **Fixed rule 5:** the bulletin is built before the audits of phases 4–6 are done (my exception, 2026-10-28).

### Rules that prevent spending

1. Agent 3 runs on an **event**, not a calendar: once a week it asks SEC "is there a new 10-Q / 10-K?" (free); if not, it does nothing. HK / A: when I put a new PDF in the `filings/` folder.
2. An archived stock is never analyzed.
3. Every agent writes a row to the `runs` table on every run (start, end, `ok` / `error`, dollars spent).

### Telegram and Hermes (one counterpart)

On Telegram my only counterpart is **Hermes**; I do not talk to the 4 agents separately. Hermes runs the agents and reads the results.

- **When a message arrives:** one summary on Sunday (new candidates, what changed on cards, stocks that already have a card and were mentioned a lot this week, non-US names mentioned a lot, data still `unclear`, new subsector proposals, the portfolio block of agent 4) · **immediately:** if the grade of a stock in my portfolio drops · **immediately:** if an agent errors · a stock that comes out solid and enters the green list. Agent 1's daily output does not go to Telegram, only to `Inbox/`. · **weekdays 08:15:** the morning bulletin (decision 2026-10-28, "Morning bulletin" above).
- **What it can do:** answer **any question I ask** (decision: 2026-10-04) — it reads the database and the cards through a **read-only** path: it can look, never change ("what does the card of XYZ say?", "what did we spend this month?") — and run a command from the **defined command list** ("watch XYZ", "I added ABC to the portfolio", "analyze XYZ now", "close warning U1 on XYZ because …"). The command list: section 10.2.
- **How messages travel (decision: 2026-10-04):** every job writes its message as plain text output; Hermes's script-only
  scheduler delivers it to Telegram, and I talk to the bots there. This path is built and tested first, in step 0
  (`docs/AIR_SETUP.md`, phase 7), before any agent.
- **Asking for missing data (decision: 2026-10-03):** if agent 3 cannot find a figure (one that landed in the ledger), it asks me —
  **when I say "analyze XYZ"** and **on Sunday** during the analyses (that run's gaps in one message).
  The message is not a cryptic one-liner; it is **plain and clear**; code fills the template, a cheap model simplifies it:
  which stock · which figure · which year · why it is needed (which measure cannot be computed) · where to find it (e.g. "10-K → cash
  flow statement → 'Stock-based compensation' line") · how to answer (e.g. `/data XYZ 2025 debt 12.3bn`). Code checks the figure I enter
  (on an inconsistency such as a 10-times gap versus other years, "are you sure?"), and the card records `source: user`;
  if no answer comes, the figure stays `unclear` and is reminded once.
- **What it does not do:** it does not freely change the database / files (only the command list) · it does not change code or rules (that work is on the development Mac) · it does not trade.
- Chat with Hermes uses my ChatGPT / Codex subscription if Hermes can log in with it (checked in step 0); otherwise a cheap but strong model (DeepSeek V4 Pro). Details: section 10.
- In step 0 (setup) this way of working is tried and confirmed.

## 4. Technology decisions

| Topic | Decision |
|---|---|
| Language | Python (one language) |
| Development | On the main Mac (Claude Code / Cursor); each agent is tried by hand here first. Bridge: GitHub |
| What runs it | Hermes Agent, on the backup MacBook Air M2 (16 GB), 24/7. No code is written on the Air: it is updated with `git pull`; `.env`, the site session, and the real SQLite live there. Hermes only schedules and reports; the calculation / analysis logic is in our code |
| Communication | One counterpart on Telegram, Hermes (section 3, "Telegram and Hermes") + Drive folders |
| AI | Agents call models through one client in `shared/` with an ordered provider list per job: my API credits first, then OpenRouter (section 10). Hermes chat: ChatGPT / Codex subscription if possible. The Claude **subscription** is not connected to Hermes (terms of use); Claude **API credits** are fine |
| Site reading | Playwright; I log in once, the session is stored; 3 passes a day, slow (section 3, "Agent 1 rules"). No AI in the page-download step; a cheap model only for the one sentence on the post that was read. **Permission:** the owner of both sites personally allowed reading (scraping) (2026-10-03); no API; condition: do not strain the site / do not abuse it |
| Model choice | One place: `settings.yaml` |
| Independence | The code does not know Hermes; each agent also runs by hand (`python -m agents.analysis`) |
| Blog possibility | Every report/card is Markdown + a header (`publish: yes/no`). No web interface for now |

## 5. Storage

| Place | What | Who reads it |
|---|---|---|
| **Drive** (`Investing/`) | PDFs, `card.md`, sector/stock reports, weekly summaries | Me |
| **SQLite** (the Air's disk, `~/investment-agents-data/`, **not** on Drive) | Figures, scores, prices, signals, lists, run records | The machine |

Every night a **backup copy** of SQLite is sent to Drive (`Investing/Backup/`).

**Database decisions (2026-10-04):**

- **One price job:** every night at 03:00 Turkey time one job in `shared/` fetches every price any agent needs — my stocks, the
  green list, SPY, gold, USD/TRY, the 11 sector funds and the linked commodities — into `prices`. No agent fetches prices on its own.
- **Times** are stored in UTC and shown in Turkey time.
- **TL entries** (gold purchases, BES) keep the TL amount and the USD/TRY rate used; the USD value is computed from them.
- **Two separate databases:** the real one on the Air, a development one on the main Mac; they never mix.
- **Two Drive folders (decision: 2026-10-04):** only the Air writes to the real `Investing/`; the main Mac writes to
  `Investing-dev/` (`DRIVE_DIR` in `.env`). Why: `card.md` is append-only — a test card from the Mac mixed into a real card could
  not be deleted.
- **Stock identity:** every stock gets a fixed internal number (and, for SEC filers, its SEC number, CIK); the ticker is only a
  label, so a ticker change (e.g. FB → META) does not break the history. I keep typing tickers. **In code (2026-10-05):** a ticker
  new to us whose CIK we already have is either a renamed ticker (the stock and its card are relabelled, with a dated note) or
  another share class of the same company (refused: the card stays under the first ticker).
- **Price history is kept:** each night adds that day's prices as new rows; old prices are never deleted or overwritten, so I can
  always look back.
- **Backups:** every night a consistent copy (made with SQLite's own backup command) goes to `Investing/Backup/`; the last 7 daily
  and the last 4 weekly copies are kept.
- **Writing at the same time:** the database runs in WAL mode with a wait time — readers never wait, and a second writer waits a
  few seconds instead of failing (e.g. my `/bought` while the 03:00 price job writes).
- **Structure changes:** the database carries a version number; each change to the tables is a small numbered upgrade step that
  the code applies on start. **Data is never lost when the structure changes** (my condition).

Tables: `stocks` (with `out_of_scope` since 2026-10-05), `articles` (full text included), `tags` (mapping: kind, maps_to, exchange, country, sector, subsector), `commodity_links`, `scores`, `missing_data` (the ledger), `financials`, `prices`, `signals` (with a status: `pending` → `done`, e.g. a drop alert handed to agent 3), `holdings` (the ledger: buys / sells via Hermes; dividends and splits added by code), `other_assets` (my gold / BES entries), `snapshots` (agent 4's weekly row), `runs` (dollars spent included). Added in phase 3 (2026-10-09): `valuations` (the valuation watch's weekly figures, agent 4 rule 7).
Added on 2026-10-04 (decided features had no place for their records): `card_entries` (one row per card entry: date, record, `grade`, `lynch_type`, `thesis_status` — the history behind the sell triggers and the archive reminder), `audits` (the auditor's results and error rate), `command_log` (every change I make: number, command, time; `/undo` uses the number), `settings` (my overrides from Telegram, e.g. `/model`), `subsectors` (the approved subsector list).

```text
Investing/                                 (Drive)
├── Inbox/                                 agent 1's daily list (title + one sentence + address)
├── Weekly/                                weekly summaries
├── Backup/                                nightly SQLite copy
└── Stocks/<TICKER> - <Company name>/      flat; sector is in the card header
    ├── card.md                            born in agent 2
    └── filings/                           HK / A-share PDFs (I upload them by hand)

investment-agents/                         (code, Git)
├── agents/eye/  counter/  research/  analysis/  portfolio/
├── shared/                                AI, SEC, price, Drive paths, database
├── settings.yaml
└── docs/  YOL_HARITASI_v2.md  BAGLAM.md  GLOSSARY.md  TASINANLAR.md
```

New code goes directly under `agents/` and `shared/` (decision: 2026-10-04); `ajanlar/` (the agent 3 prototype and the
backtests) stays as an archive.

## 6. Budget

- AI / API: **at most 25–30 $ / month**. Expected once running: ~6–11 $ / month on OpenRouter prices (agent 1 ~1–5 $, measured in the model test; agents 2 + 3 ~4–5 $; web search ~0.6 $); while my API credits last, close to 0 (section 10)
- Emtia Defteri + Dragonomi subscriptions are **outside** this budget
- OpenRouter: a fixed monthly limit of **15 $**, a Telegram warning at **10 $**; the `runs` table answers "what did we spend this month?" from Telegram

## 7. To bring from the old project (investment-intelligence, `v1-arsiv`)

No bulk copy; when needed, with a line in `TASINANLAR.md`:

- SEC client + companyfacts mapping (including the convertible-debt fix)
- Price fetch (Yahoo / Stooq)
- Emtia Defteri data format
- Backtest scripts (5-8-13 daily / weekly)

Not brought: the 9-stage gate system, the final FA color logic, the handoff documents.

## 8. Steps

| Step | Work | Counts as done if… |
|---|---|---|
| **0. Setup** | Mac settings (sleep off, separate user, FileVault), Hermes, Codex login, OpenRouter limit, Drive on the desktop, Telegram bot | I can exchange messages on Telegram, a scheduled trial job writes a file to Drive, and a scheduled job's message arrives on Telegram |
| **1. Analysis + card** | `shared/` + SQLite + agent 3, 3–5 US stocks | **Acceptance test of at least 20 stocks, figures compared by hand with the 10-K;** 3 stocks have a card on Drive; a second run appends a new dated entry without deleting the old one; **the trial-set test passes:** 3–5 companies everyone accepts as quality come out solid, 1–2 companies known to be weak do **not** come out solid, trap examples are classified correctly (in the old system no stock could enter the green list; if the quality names do not come out solid the rules are too tight, if the weak names come out solid the rules are too loose) |
| **2. Eye** | Both sites with Playwright, 3 passes a day | For 1 week every pass fills `articles` (one sentence + full text + mapped tags) and the site never once answers "too many requests" / a block |
| **3. Research** | 1B Counter + agent 2: reading + web search + score + reason + opening the card | The weekly report is on Drive and on Telegram; cards for candidate stocks open on Drive |
| **4. Portfolio** | Ledger, value and weights, benchmark against SPY and gold, total wealth, new-money ranking with the 25% note, drop alert, valuation info; no sell signals; code only | The ledger test passes (section 3, "Agent 4 rules"); the Sunday summary shows the portfolio block (value, return, SPY and gold shadows, weights, total wealth, new money with the 25% note); a drop alert triggers agent 3's check |

These steps are built as phases 0–6 in `docs/archive/IMPLEMENTATION_PLAN.md` (2026-10-04): the order, the checks and when each counts as done.

## 9. Open topics (decided together before coding)

**Decision order (2026-10-03):** all decisions and plans first, then code.

1. ~~Overall frame~~ ✅ (2026-10-03: card = the stock card, working principle, site permission, development / runtime split)
2. ~~Architecture~~ ✅ (2026-10-03: section 3 — flow, stock states, in_portfolio, event-driven runs, Telegram / Hermes)
3. ~~Agent 1 (Eye)~~ ✅ (2026-10-03: section 3, "Agent 1 rules")
4. ~~Agent 2~~ ✅ (2026-10-03: Counter, sector list, reading, commodity link, birth of the card, score rules — section 3)
5. **Agent 3** — ✅ (2026-10-03 / 04: rules + 2 external reviews applied + prototype and golden set 10/10 + AI auditor — section 3). **Left:** third review
6. ~~**Agent 4**~~ ✅ (2026-10-04: weekly price watcher — new-money ranking, drop alert, valuation and weight info; no sell signals; market filter not used in v1 — section 3). Renamed **Portfolio** the same day: ledger, benchmark against SPY and gold, total wealth, the 25% note; code only. Later: a macro "shrink, do not sell" idea
7. ~~**Implementation plan**~~ ✅ — section 10. ✅ 10.1 models and providers, ✅ 10.2 Hermes command list, ✅ 10.3 Air setup checklist (2026-10-04). Database points settled (2026-10-04, section 5). ✅ 10.4 the implementation plan, phase by phase: `docs/archive/IMPLEMENTATION_PLAN.md` (approved 2026-10-04; replaces "10.4 coding order")

Topic notes:

- ~~**Agent 2 score rules.**~~ ✅ section 3, "Score rules".
- **Card format.** Which metrics, which checks, how the "reason" section is written. Fundamental-analysis result in 3 classes: **solid / mid / weak**; only solid ones go to agent 4 (the green list). **To be discussed with agent 3:** if data is missing, Hermes asks me for it on Telegram (I find it and provide it, the agent continues the calculation) — control stays with me, the work stays with the agent.
- ~~**Agent 4 rules.**~~ ✅ section 3, "Agent 4 rules". No market-filter selling in v1; later idea: shrink the portfolio on a macro reason (e.g. rising rates).
- ~~**Site terms of use.**~~ ✅ The site owner gave permission (see section 4, Site reading).
- **HK / A-share data** (⏸ deferred — version 1 is US only). Which figures will be taken from the PDF by hand / by AI. Note: US filings do not need PDF / OCR (SEC figures are a ready table). Most HK / A PDFs contain text → read with a free Python library; OCR only for a scanned (image) PDF, and that too is free on the computer.
- **PDF reader (2026-11-07) — discussed, not built.** A broker research PDF becomes one email. It is not wired to the card or the 10 measures, and it is not the HK / A-share filing reader in the line above. Full note: `docs/PDF_READER_PLAN.md`.

## 10. Implementation plan

### 10.1 Models and providers (decision: 2026-10-04)

**Language:** every system output is **English** — cards, reports, the Sunday summary, Telegram messages and commands; I talk to
Hermes in English. The sources are Turkish (Emtia Defteri, Dragonomi), so agent 1 reads Turkish and writes its one sentence in
English — checked in the model test. (My working conversations about the project stay in Turkish — `AGENTS.md`.)

| Job | Model | Effort | Fallback |
|---|---|---|---|
| **Cheap** — agent 1's one sentence, new-tag classification, making Telegram messages plain | **DeepSeek V4 Flash** | — | Gemini Flash-Lite or GPT-6 Luna if the test is poor |
| **Strong** — agent 2 (tone, news flow, score reasons), agent 3 ("why?" answers with quotes, first thesis, thesis check, drop-alert check) | **Claude Sonnet 5.5** | **high** | **DeepSeek V4 Pro**, then **GPT-6 Sol** (high) — changed 2026-10-09 |
| **Hermes chat** (Telegram) | my ChatGPT / Codex subscription, if Hermes can log in with it (checked in step 0) | — | **DeepSeek V4 Pro** (cheap, strong for its price) |
| **Auditor** (agents 2 and 3; section 3, "AI auditor") | **Claude Sonnet 5.5** (changed 2026-10-09; was DeepSeek V4 Pro, a different family) | **high** | **DeepSeek V4 Pro**, then **GPT-6 Sol** (high) |

Not needed for routine work: Opus 5.5 / GPT-6 Astra (the code does the arithmetic; the model reads and explains). A one-off use
(e.g. one first thesis) is possible with a Telegram override.

**Who writes the first thesis:** the AI (strong model), decided in section 3.

**Provider order (per job, in `settings.yaml`):** my API credits first, then OpenRouter. The client in `shared/` tries the list in
order; on an error, exhausted credit or quota it moves to the next one; every call's cost goes to `runs`.

```yaml
cheap:  [deepseek: deepseek-v4-flash,          openrouter: deepseek/deepseek-v4-flash]
strong: [anthropic: claude-sonnet-5.5 (high),  deepseek: deepseek-v4-pro,  openai: gpt-6-sol (high),
         openrouter: anthropic/claude-sonnet-5.5 (high),  openrouter: deepseek/deepseek-v4-pro,  openrouter: openai/gpt-6-sol (high)]
auditor: the same six as strong (2026-10-09)
```

**Strong order changed (my decision, 2026-10-09):** Claude Sonnet 5.5 high is always first; then DeepSeek V4 Pro, then GPT-6 Sol
high; my credits first, then the same three through OpenRouter. When the writer falls back to DeepSeek, the auditor skips DeepSeek on
its own and uses GPT-6 Sol. `effort: high` now also reaches OpenAI (`reasoning_effort`) and OpenRouter (`reasoning.effort`); before
it reached only Anthropic. Prices checked on the providers' pages the same day: DeepSeek raised them — V4 Pro 1.32 / 3.96 $ and V4
Flash (served by V4.1 Flash) 0.30 / 1.20 $ per million tokens at peak hours (off-peak is half; `settings.yaml` keeps the peak price,
the cautious count); Sonnet 5.5 and GPT-6 Sol 2 / 10 $. (OpenAI points to a newer GPT-6.1 Sol at the same price; not used.)

**Strong order changed again (my decision, 2026-10-18).** The Anthropic credit ended 2026-10-19 and I do not top it up this month.
Now `strong` and `auditor`: DeepSeek V4 Pro first, GPT-6 Sol high second, Claude Sonnet 5.5 high last (it works again as a fallback
when I put 10 $ on it next month), then the same three through OpenRouter. OpenRouter stays as it is (unused, harmless). Web search
works only through Anthropic, so while it has no credit the news step says "unclear" (1 point). The auditor is now of the same family
as the writer (DeepSeek), so the auditor test set is rerun on the Air; if DeepSeek as auditor misses cases, the auditor's first place
goes to GPT-6 Sol (one line in `settings.yaml`). **To talk about when I am home (about 2026-10-23):** my ChatGPT / Codex
subscriptions through Hermes. Note for that talk: a subscription is not an API key, and the agents run as script-only jobs that do
not know Hermes (AGENTS.md); using the subscription for agent work needs a new bridge (a call through Hermes or the Codex tool) and
a check that the subscription's terms allow automatic use. It is a design decision, not a setting.

**Model trial plan (my decision, 2026-10-19).** No model change for now. Claude ran the heavy jobs and the auditor until 2026-10-18; DeepSeek V4 Pro
runs them from now on; at home a week with Codex / ChatGPT follows, and then I choose the model per job. Cheap model (Eye sentences, tag
classes): DeepSeek V4 Flash stays; no reason to pay for Pro there. What to watch meanwhile: the "why" sentences on the cards, the number of
`unverified` per week, the monthly spend, the Eye tags. A note on fairness: the scheduled weeks call the heavy models rarely (few new stocks),
so weekly outputs alone are a thin comparison; run the same 3–4 stocks side by side with `modeltest` (blind A / B). If the auditor shows
weakness, GPT-6 Sol goes first for the auditor (one line in `settings.yaml`).

**My credits (2026-10-04):** Anthropic API 90 $ (expires 2026-10-19), DeepSeek 10 $, OpenAI API 5 $. The system will not be live
before 10-19, so the Anthropic credit is for development: the model test, agent 3's AI parts, the 20-stock acceptance test (≈ 4–5 $
with Sonnet). It is **not** spent just to use it up. DeepSeek's 10 $ covers agent 1 for years; OpenAI's 5 $ covers the GPT tests.
Using the ChatGPT subscription inside the agents (through the Codex command-line tool) is possible but not planned (quota locks,
unclear terms); it can be added as a provider later.

**Choosing by test, not by guess:**
- cheap: 20 real posts → the model's English sentences side by side; I choose.
- strong: two companies' "why?" answers from Sonnet 5.5 and GPT-6 Sol, shown **without model names**; I choose.

**Model change from Telegram (Hermes command list):**
- one job: `analyze XYZ with opus-5.5`
- from now on: `set strong model to gpt-6-sol`
The override lives in the database on the Air (not in `settings.yaml` in git, so the repo stays clean); every change is logged; the
spend limit still applies.

**Data sent to models — only what the job needs.** Post texts and filings go out; my holdings, trades, amounts and portfolio do not
go to a model unless a job needs them (e.g. Hermes answering my own question). Where a provider processes the data (US, Europe
or China) does not matter to me; DeepSeek's own API is used directly (decision: 2026-10-04).

**Spend safety:** OpenRouter monthly limit 15 $, a Telegram warning at 10 $ (section 6).

### 10.2 Hermes command list (decision: 2026-10-04)

Hermes may change something **only** through these commands; anything not on the list it cannot do ("not on the command list").
All commands are registered in the Telegram `/` menu with a short description (names: lowercase, one word — Telegram's rule).
I can also write a plain sentence ("I bought 10 KO at 85.65"); Hermes maps it to a command and shows the exact command in its
confirmation. Clashes with Hermes's own built-in commands are checked in step 0; on a clash ours is renamed.

**Rules:** (1) every command that changes something — a correction too — asks for confirmation first — Hermes lists exactly what will change, and runs
it only after `yes`; (2) every change is logged (what, when, which command) and gets a number, shown when it is done (the
number exists only after `yes`; decision: 2026-10-04); (3) each command is a small Python function in our code
(`python -m shared.commands …` style) — Hermes calls it, it never edits tables or files itself; (4) **the lock on my `yes` is
Hermes's own approval (decision: 2026-10-04):** a command run with `--yes` waits for my approval on Telegram in Hermes's
approval mode; our code does not try to prove my `yes`. Checked on the Air (`docs/AIR_SETUP.md`, phase 7). If Hermes cannot do
this, the preview gives a one-time code and `--yes` runs only with it.

**A. Information (changes nothing, no confirmation)**

| Command | What it does |
|---|---|
| `/help` | lists all commands with a short description |
| `/summary` | shows the latest Sunday summary again |
| `/green` | the green list: type, grade, price line |
| `/candidates` | this week's candidates with scores and reasons |
| `/card KO` | summary of the latest card entry + Drive link |
| `/portfolio` | the portfolio block: holdings (quantity, average cost, weight, gain / loss), benchmark against SPY and gold, total wealth and its share of the goal |
| `/missing` | missing figures waiting for me |
| `/spend` | this month's AI spend by provider; how much is left of the limit |
| `/model` | which job runs on which model now |
| `/status` | system health: when each agent last ran, any errors |
| `search` | (2026-10-28, "Morning bulletin" 9) a DeepSeek web search now: a short neutral answer in Turkish with numbered sources; in Telegram in plain words ("ara: …") |

Beyond these commands I can ask Hermes anything; it answers from the database and the cards, read-only (section 3, "Telegram and Hermes").

**B. Actions (change something, ask for confirmation)**

| Group | Command | Example | What changes |
|---|---|---|---|
| Stock state | `/watch` | `/watch KO` | `candidate` → `watching`; agent 3 starts the card; a note on the card. A stock with **no card**: agent 2 opens the card first ("added by me"), then agent 3 — the confirmation shows the estimated cost (section 3, agent 2 rule 7) |
| | `/archive` | `/archive KO` | `watching` → `archived`; no new analysis or spend; a note on the card |
| | `/unarchive` | `/unarchive KO` | `archived` → `watching` |
| Portfolio | `/bought` | `/bought 10 KO 85.65` (date and fee optional) | a `buy` row in `holdings`, local `watching`, a portfolio flag from the ledger and a dated card note |
| | `/sold` | `/sold 5 KO 92.10` | a `sell` row; when the position reaches 0, `in_portfolio = no` (and an open sell question closes) |
| | `/keep` | `/keep NEM 6 gold is a cycle, the thesis stands` | answers an open sell question with "not selling, because …": a dated card note; the question comes back in 6 months (1 to 24; rule 57) |
| | `/gold` | `/gold 1 4689` | a gold purchase: grams and the TL price per gram (a sale: minus grams) → a new dated row in `other_assets` (total wealth); a price more than 20% from that day's gram price → "are you sure?" |
| | `/bes` | `/bes 8670 245000` | this month's BES payment and the BES total (TL) → a new dated row in `other_assets`; a total more than 50% away from the last one → "are you sure?" |
| Analysis | `/analyze` | `/analyze KO` or `/analyze KO opus-5.5` | runs agent 3 now (filing + latest news); the confirmation shows the **estimated cost**. It cannot be undone — its card entry stays (append-only); a wrong figure is fixed with `/data`, then a new `/analyze` (2026-10-05) |
| Card | `/closewarning` | `/closewarning KO U1 one-off tax deposit, not recurring` | the warning closes; a note with the reason; it does not reopen unless the condition changes |
| | `/thesis` | `/thesis KO <corrected point>` | my correction of the AI's thesis as a note; the old thesis is not deleted |
| | `/note` | `/note KO met management at a conference…` | my free note on the card |
| Data | `/data` | `/data NKE 2026 interest 0.25bn` | enters a missing figure I was asked for; code checks it is plausible (a 10× gap vs other years → "are you sure?"); the card says "source: user" |
| | `/tag` | `/tag rio-tinto RIO` | fixes a wrong tag mapping; the tag is not asked to the AI again |
| Settings | `/model` | `/model strong gpt-6-sol` · `/model strong default` | persistent model override (in the Air database), or back to the default |
| | `/subsector` | `/subsector add Uranium Energy` | approves a new subsector (the answer to "add a new subsector?") |
| Fix (decision: 2026-10-04) | `/undo` | `/undo` · `/undo 42` | cancels my last change, or change #42; **nothing is deleted:** a ledger row (`holdings`, `other_assets`) is marked `void` and kept; a stock-state change goes back with a dated card note; a card note gets a dated "withdrawn" note. **A correction in a plain sentence:** I write "my KO buy was wrong, 10 not 100" → Hermes prepares two commands (`/undo` for the wrong row + the right `/bought`) and shows them to me → **nothing changes until I say `yes`** → then both run. An `/undo` itself cannot be undone: I send the right command again (decision: 2026-10-04) |

`/model` appears in both groups: without arguments it only shows; with arguments it changes.

**Deliberately not on the list:** changing rules, thresholds or code (done on the development Mac; no code is written on the Air) ·
deleting a card entry (append-only) · buy / sell orders (the system never connects to a broker) · changing the spend limit from
Telegram (only in the OpenRouter dashboard, for safety).

**Finding (2026-10-19, from my Telegram test): our `/` commands do not reach us.** Hermes' own gateway answers every message that starts with
`/`: `/help` shows Hermes' commands (not ours); `/green` and `/data` came back "Unknown command … resend without the leading slash to send as a
regular message". So the BotFather menu of `docs/telegram_setcommands.txt` is misleading, and four of our names are **taken by Hermes**:
`/help`, `/status` (its session info), `/model` (switches Hermes' own model) and **`/undo` (backs up Hermes' conversation turns — it does not
undo our change)**. What works today: the same words **without the slash** ("green", "data TSLA 2022 marketable_securities 0.25bn", "status",
"undo") as a normal message; Hermes' skill `investment-agents-ops` then runs `shared.commands`. A durable fix is to be chosen at home (one Hermes
skill command with arguments, Hermes quick commands, or another bridge); nothing is changed until then. The commands themselves are fine
(tested in isolation).

**Decision (my choice, 2026-10-19): Telegram stays in plain words, nothing is built.** Hermes confirmed (Task 21) that a message without the
slash is read as a normal message and it runs `shared.commands` through its skill `investment-agents-ops` ("analyze Nvidia", "give me the
green list", "BES …", "gold …"). The `/` menu is not used (tapping it gives "Unknown command"); `/undo` `/model` `/status` `/help` are Hermes'
own, so a correction is asked in words ("undo my last change"). Rules for money entries, because words can be vague: **BES is in TL** (the
payment and the BES total), **gold needs grams and the TL price per gram and says whether it is a purchase**; every change still shows a
preview and waits for my "yes" — read the preview before saying it.

### 10.3 Air setup — step 0 (decision: 2026-10-04)

Checklist: `docs/AIR_SETUP.md` (7 phases: the Mac, tools and project, Drive, Telegram bot, Hermes, OpenRouter, tests). Key
points: a separate macOS user, FileVault, no sleep on power, Screen Sharing / SSH from the main Mac; a read-only GitHub deploy
key; `.env` with `chmod 600`, never committed; the bot talks only to my Telegram user ID; Hermes logs in with the ChatGPT
subscription, runs as a launchd service, its terminal powers limited to our command scripts; agents run as script-only cron jobs
(no LLM); OpenRouter key with a 15 $ monthly limit. Done when the tests in phase 7 pass.

### 10.4 Implementation plan (2026-10-04)

Phase by phase, in its own document: `docs/archive/IMPLEMENTATION_PLAN.md` — how each phase is built, audited in a separate session,
checked on my Mac and merged into main as one commit.


### 10.5 Later ideas from the old system (2026-10-16) — NOT built, notes only

Source: the comparison with `investment-intelligence` (tag `v1-arsiv`). **My decision (2026-10-16): do not add anything more now.**
The system has not yet shown its normal output (first automatic Sunday chain 2026-10-18); a new warning added before that makes it hard
to tell what a result comes from. Only the `finance_arm` warning was built (rule 49). The three below wait. **Rule for all three:** a
trial first, written down; if it fires on most cards (noise) it is dropped; at most one at a time; each only after the Sunday chain
has run cleanly for 4 weeks.

1. **Return-on-capital trend warning.** Idea: the yearly capital return (measure 4's per-year figures) fell three years in a row
   while the capital tied up grew → one line "new money earns less than the old". Old name: `ROIIC deterioration` /
   `persistent value-destroying reinvestment`. Uses numbers agent 3 already has; no new data. Trial: run on the 10 golden stocks
   and the 20 acceptance stocks, count how many fire.
2. **A hint in the first-thesis prompt.** One sentence asking that the 3 "things that would break the thesis" look at customer or
   supplier concentration (one customer ≥ 10% of revenue), regulation, and dependence on one country or product. Old source: Stage 9
   questions S9-M4 / M5 / M6 / M8. Trial: 2–3 stocks, a few cents; do it after the model order settles (the Anthropic credit ends
   2026-10-19).
3. **Reverse DCF** ("what yearly free-cash growth does today's price assume?", compared with the past growth). Not an intrinsic-value
   calculation, so it does not break "no intrinsic value for now". Only for green-list stocks, an information line next to PEG. The old
   numbers (discount rates, bands) are `NOT_LOCKED` and were never validated: take the idea, not the numbers.

**Looked at and left out:** management incentives and succession (they live in the proxy statement, not the 10-K; heavy and
judgement-based) · industry structure, macro and geopolitics maps (need forecasts) · the old intelligence module `ri/` (the Eye and
the Counter do this) · the run registry (the card is already append-only and dated) · GREEN / ORANGE / RED synthesis (solid / mid /
weak does the same job, simply) · a second price source (the old Stooq is broken).

### 10.6 Decisions from the Berkshire study (2026-12-11) — decided; built: B1 + B2, A4, D3 (accepted); E3, F1 + F2, C1, E1, A1 (built 2026-12-13, rules 58–65, live trial open)

Source: the private repo `jansoganci/berkshire-study` (every Berkshire letter 1965–2024 and meeting 1994–2025), its
`final/compare.md` (Buffett's rules ↔ this system, a gap list; item IDs below are that file's) and two independent audits of it.
Only the analysis after the reading is in scope (agent 3, agent 4); the Eye and the Counter are unchanged. **Each item below is built
on its own, after its design is written and I say yes (fixed rule 5 and the approval rule).** Design of B1, A4 and D3 comes first.

| ID | Item | Decision | Notes |
|---|---|---|---|
| B1 | **Moat question in the first thesis: "why is it good, and will it last?"** | Yes | Design open: what is asked, the criterion, what answer comes back, how it is used. The figures behind "is it good" stay. The 10 measures live only in the card's data block (raw figures are in `financials`, PEG / FCF yield in `valuations`); comparing a stock with its rivals needs the measures in a table or recomputed from `financials`, and only stocks with a card can be compared. |
| B2 | **The 3 "things that would break the thesis"** | Yes, partly | Add **the durability of the competitive advantage** (a rival copies the business, margins fall toward the industry). **No** separate "trust in management" item: a stock whose management I do not trust is not bought, and its traces are already measured (dilution: `share_count`; a sudden CEO / CFO departure: agent 2's serious-negative list). Designed together with B1. |
| D3 | **An unanswered sell suggestion** | Yes, my design | Asked every week until answered. My answer is either "sold" or "not selling, because …, ask again in N months": the reason goes to the card as a dated note, and the question comes back on that date. Buffett: Tesco 2014 ("dawdling", "thumb-sucking"). **Designed and built 2026-12-13 (rule 57): only a sent suggestion on a held stock; a partial sale keeps asking; `keep KO 6 <reason>`, 1 to 24 months; closes by itself when the trigger is gone. Accepted 2026-12-13 after a live trial on a copy of the production database.** |
| E3 | **A second look when I buy** | Yes | The `bought` preview shows one more line: the card's grade, the price line and the open warnings. It blocks nothing. Buffett: "Next time I'll call Charlie" (2013). **Built 2026-12-13 (rule 60).** |
| E4 | No buying on borrowed money | No | I buy from savings, never on credit; nothing to build or write. |
| F1 + F2 | **How the system is judged** | Yes | (1) **Two currencies:** the dollar bucket (US and other foreign stocks) is judged against **SPY** (does my picking work?) and **US inflation** (does it grow in real dollars?); the TL bucket (BES) against **TÜFE**; total wealth against the 800 thousand $ goal (exists). Gold stays as a shadow. (2) **Five years:** stock picking is judged against SPY over 5 years, counted from my first real buy; every month "month X of 5 years"; the rule written in advance: if after 5 years I have not beaten SPY, new money goes to an index fund (the decision stays mine). (3) **How often:** the comparison leaves the weekly Sunday summary (weekly keeps value and weights); **the first Sunday of each month** shows the comparison block (SPY, US inflation, TÜFE, months when SPY fell, the 5-year counter, and the context line "in years when the S&P rises more than 15% a quality portfolio often lags"); **once a year** an information block (SPY, gold, BIST 100 in $, USD/TRY, TÜFE, US inflation, BTC). Data: US inflation from FRED (free); TÜFE needs a new source (to be chosen in the design). Buffett: five-year periods (2009, 2012 letters); 90% index fund for his wife (2014 meeting). **Built 2026-12-13 (rule 65): US inflation from FRED `CPIAUCNS`; BES vs TÜFE on its TL total.** |
| A4 | **Capital intensity** | Yes | Capex ÷ revenue (or ÷ operating cash) and its 3-year direction. **Designed and built 2026-12-13 (rule 56): ÷ revenue as the measure, ÷ operating cash in its note, no mark, `capex_rising` at +5 points in 3 years.** Why now: AI capex is rising fast while returns are uncertain (also seen in CDS spreads). Buffett: "Think airlines" (2007); the Magnificent 7 question (2025 meeting). |

| C1 | FCF-yield threshold tied to the US 10Y | Yes | **Built 2026-12-13 (rule 63):** attractive ≥ 10Y + 1 point, fair ≥ 10Y − 2 points; 5% / 2% without a 10Y. |
| E1 | Sector-weight warning | Yes | **Built 2026-12-13 (rule 64):** a sector above 30% of the stock value, a line in the portfolio block. |
| A1 | Capital return without goodwill | Yes | **Built 2026-12-13 (rule 61):** goodwill and other intangibles out; information only. |

The rest of `final/compare.md` §4 (32 items) is not decided yet.

**Where I see the results (my decisions, 2026-12-11):**

| Item | Card (Drive `card.md`) | Telegram | Decision Desk (karar.truecost.lol) |
|---|---|---|---|
| B1 + B2 | in the thesis of every new card | in the analysis message; the bulletin's thesis tag uses the new breaks | yes, on the Ajan page next to the card (after card and Telegram work) |
| A4 | as a measure in every analysis | only when it becomes a warning (agent 3's notes in the Sunday summary) | yes, as a measure on the Ajan page (later) |
| D3 | my answer ("not selling, because …") as a dated note | **the Wednesday open-items message**, at the top: sell suggestions waiting for an answer | **no** (portfolio) |
| E3 | — | the `bought` preview, before I confirm | **no** (portfolio) |
| F1 + F2 | — | the first Sunday of the month (comparison block), January (yearly block); the same text in Drive `Weekly/` | **no** (portfolio) |

- **The export rule stays as it is:** nothing about my portfolio (holdings, values, `in_portfolio`, the shadows) ever goes to Decision Desk
  (`docs/EXPORT_PLAN.md`; my decision of 2026-12-05, confirmed 2026-12-11).
- **The Wednesday open-items message gets a redesign** (it is hard to read today); D3 is designed together with it.
- **Existing cards are reviewed again under the new rules, last, in parts:** after B1, B2 and A4 are built and tried, two cards per step
  (10 cards → 5 steps). The card is append-only, so a review is a new dated entry, never a rewrite of the old thesis.
- **D3 asks every week (my decision, 2026-12-11):** only for a held stock with an open sell suggestion from agent 3, in every
  Wednesday message until I answer.
- **TÜFE source (my decision, 2026-12-11):** TCMB EVDS 3 (free REST API, JSON; TÜİK's figures). Series `TP.TUKFIY2025.GENEL` (general
  CPI, 2025 = 100). The key comes from my EVDS profile (Profilim → API Key), sits in `.env` as `EVDS_API_KEY` and goes in the request's
  `key` header, never in the address. Monthly change = this month's index ÷ last month's − 1; yearly change = this month's index ÷ the
  same month a year earlier − 1 (not a 12-month average). Always the last month that has a value; a month that has not come out yet is
  never shown as new. The figures are checked against TCMB's own table on the first run. US inflation: FRED (chosen in the F1 + F2 design).
- **The card reviews are on the to-do list, after everything else is built** (my decision, 2026-12-11); I may run them from the Air.
- **Order of the work (my decision, 2026-12-11):** (1) the first package, one design session each: B1 + B2 → A4 → D3 with the
  Wednesday message → E3 → F1 + F2; (2) then the three heavy items of the other 28: **C1** the FCF-yield threshold tied to the US
  10-year rate (it changes every stock's price line) · **E1** a sector-weight warning in the Sunday summary · **A1** capital return
  without goodwill (net tangible) beside today's figure; (3) last, the card reviews. Each is built only after my yes.
- **B1 + B2 design, first decisions (2026-12-11):** the moat is asked in the first thesis (same call): customer (`consumers` ·
  `businesses` · `governments` · `mixed`), kind (`brand` · `switching_cost` · `network` · `cost_advantage` · `scale` · `licence` ·
  `technology` · `none`; list approved as it is), one sentence why a rival cannot easily take the customers, and a word-for-word quote
  from the filing. Result: `shown` (quote checked and the figures agree: capital return good, or operating margin good and stable) ·
  `claimed` (quote but the figures do not agree → a warning) · `none`. **The moat does not change the grade** (my decision). **It is
  stored in the database** (my decision; layout proposed, waiting for my yes). B2: still 3 breaks, at least one about how the moat
  could wear away. Asked only in the first thesis and in the card reviews.
- **The other 25 items of `final/compare.md`:** 13 medium (A2, A3, A5, C2, D1, D2, E2, E5, E6, E9, F4, G1, G2; G1, the market-value
  band, already waits for my decision) — looked at later, maybe never · 12 light, already covered or only for a wider scope (A6, B3,
  C3, C4, E7, E8, F3, F5, G3, G4, H1, H2) — not now.
