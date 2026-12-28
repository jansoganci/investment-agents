"""Numbered upgrade steps. The database carries its version in `PRAGMA user_version`.

Rules (roadmap section 5, "Structure changes"):
- A step is never edited after it is merged; a change is a new step with the next number.
- A step only adds (tables, columns, indexes, triggers) or rebuilds a table by copying every row. Data is never lost.
  A rebuild: CREATE TABLE x_new … · INSERT INTO x_new SELECT … FROM x · DROP TABLE x · ALTER TABLE x_new RENAME TO x ·
  then the indexes and triggers of x again. The upgrade runs with the foreign-key check off and checks every link
  (`PRAGMA foreign_key_check`) before it commits.
- Times are UTC text (`2026-10-04T20:15:03Z`). A missing figure is NULL, never 0.
- Names and values follow docs/GLOSSARY.md; CHECK lists hold the glossary values.
"""

STEP_1 = """
-- Stock identity = internal number (id) + CIK for SEC filers; the ticker is only a label.
CREATE TABLE stocks (
    id            INTEGER PRIMARY KEY,
    cik           TEXT UNIQUE,
    ticker        TEXT NOT NULL,
    company       TEXT,
    exchange      TEXT,
    country       TEXT,
    sector        TEXT,
    subsector     TEXT,
    status        TEXT NOT NULL CHECK (status IN ('candidate', 'watching', 'archived')),
    grade         TEXT CHECK (grade IN ('solid', 'mid', 'weak', 'unclear')),
    lynch_type    TEXT CHECK (lynch_type IN ('fast_grower', 'stalwart', 'slow_grower', 'cyclical', 'unprofitable',
                                             'turnaround', 'asset_play')),
    in_portfolio  TEXT NOT NULL DEFAULT 'no' CHECK (in_portfolio IN ('yes', 'no')),
    added_by      TEXT CHECK (added_by IN ('counter', 'user')),
    opened        TEXT,
    last_entry    TEXT,
    created_at    TEXT NOT NULL
);
CREATE INDEX stocks_ticker ON stocks (ticker);

-- Agent 1: one row per post, downloaded once.
CREATE TABLE articles (
    id            INTEGER PRIMARY KEY,
    url           TEXT NOT NULL UNIQUE,
    site          TEXT NOT NULL,
    title         TEXT,
    published_at  TEXT,
    tags          TEXT,                         -- JSON list of the post's tags
    sentence      TEXT,                         -- the one neutral English sentence
    full_text     TEXT,
    read_deep     INTEGER NOT NULL DEFAULT 0 CHECK (read_deep IN (0, 1)),
    text_missing  INTEGER NOT NULL DEFAULT 0 CHECK (text_missing IN (0, 1)),
    created_at    TEXT NOT NULL
);

-- Tag mapping: a tag is classified once; I can correct it (`/tag`).
CREATE TABLE tags (
    id            INTEGER PRIMARY KEY,
    tag           TEXT NOT NULL UNIQUE,
    kind          TEXT CHECK (kind IN ('company', 'commodity', 'sector')),
    maps_to       TEXT,
    exchange      TEXT,
    country       TEXT,
    sector        TEXT,
    subsector     TEXT,
    source        TEXT CHECK (source IN ('ai', 'user')),
    created_at    TEXT NOT NULL
);

CREATE TABLE commodity_links (
    id            INTEGER PRIMARY KEY,
    stock_id      INTEGER NOT NULL REFERENCES stocks (id),   -- the company
    commodity     TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('producer', 'user')),
    source        TEXT,
    created_at    TEXT NOT NULL
);

-- Agent 2: 5 criteria × 0–2; every criterion has a reason (JSON: criterion → reason).
CREATE TABLE scores (
    id               INTEGER PRIMARY KEY,
    stock_id         INTEGER NOT NULL REFERENCES stocks (id),
    week             TEXT NOT NULL,
    mentions         INTEGER CHECK (mentions BETWEEN 0 AND 2),
    tone             INTEGER CHECK (tone BETWEEN 0 AND 2),
    sector_tailwind  INTEGER CHECK (sector_tailwind BETWEEN 0 AND 2),
    news_flow        INTEGER CHECK (news_flow BETWEEN 0 AND 2),
    quick_health     INTEGER CHECK (quick_health BETWEEN 0 AND 2),
    score            INTEGER CHECK (score BETWEEN 0 AND 10),
    reasons          TEXT NOT NULL,
    created_at       TEXT NOT NULL
);

-- The missing-data ledger (agent 3).
CREATE TABLE missing_data (
    id            INTEGER PRIMARY KEY,
    stock_id      INTEGER NOT NULL REFERENCES stocks (id),
    year          TEXT,
    figure        TEXT NOT NULL,
    names_tried   TEXT,                         -- JSON list of XBRL names tried
    status        TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'tag_added', 'absent')),
    created_at    TEXT NOT NULL
);

-- Figures from filings, one row per figure and period; value NULL = not found (missing ≠ 0).
CREATE TABLE financials (
    id            INTEGER PRIMARY KEY,
    stock_id      INTEGER NOT NULL REFERENCES stocks (id),
    period_end    TEXT NOT NULL,
    period_type   TEXT NOT NULL CHECK (period_type IN ('annual', 'quarter', 'ttm')),
    form          TEXT,                         -- 10-K, 10-Q, 20-F
    figure        TEXT NOT NULL,
    value         REAL,
    unit          TEXT,
    xbrl          TEXT,                         -- the tag the figure came from (trace)
    filing        TEXT,                         -- accession number (trace)
    source        TEXT CHECK (source IN ('sec', 'user')),
    created_at    TEXT NOT NULL
);
CREATE INDEX financials_stock ON financials (stock_id, figure, period_end);

-- Daily closes from the one nightly price job. History is kept: one row per symbol and day, never overwritten.
CREATE TABLE prices (
    id            INTEGER PRIMARY KEY,
    symbol        TEXT NOT NULL,                -- a ticker, SPY, gold, USD/TRY, a sector fund …
    date          TEXT NOT NULL,
    close         REAL,
    adj_close     REAL,
    currency      TEXT,
    source        TEXT,
    created_at    TEXT NOT NULL,
    UNIQUE (symbol, date)
);

CREATE TABLE signals (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL CHECK (kind IN ('new_money_rank', 'weight_cap', 'drop_alert', 'expensive')),
    stock_id      INTEGER REFERENCES stocks (id),
    date          TEXT NOT NULL,
    detail        TEXT,                         -- JSON
    status        TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done')),
    created_at    TEXT NOT NULL
);

-- The ledger: one row per event, append-only. `/undo` marks a row void, never deletes it.
CREATE TABLE holdings (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL CHECK (kind IN ('buy', 'sell', 'dividend', 'split')),
    stock_id      INTEGER NOT NULL REFERENCES stocks (id),
    date          TEXT NOT NULL,
    quantity      REAL,
    price         REAL,                         -- USD per share
    fee           REAL,
    amount        REAL,                         -- USD (dividend, after withholding)
    split_ratio   REAL,
    command_id    INTEGER REFERENCES command_log (id),
    void          INTEGER NOT NULL DEFAULT 0 CHECK (void IN (0, 1)),
    voided_by     INTEGER REFERENCES command_log (id),
    created_at    TEXT NOT NULL
);

-- My gold and BES entries. TL entries keep the TL amount and the USD/TRY rate used.
CREATE TABLE other_assets (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL CHECK (kind IN ('gold', 'bes')),
    date          TEXT NOT NULL,
    grams         REAL,                         -- gold; a sale is minus grams
    price_try     REAL,                         -- gold: TL per gram
    payment_try   REAL,                         -- BES: this month's payment
    total_try     REAL,                         -- BES: the total in the BES app
    usdtry        REAL,                         -- the rate used
    command_id    INTEGER REFERENCES command_log (id),
    void          INTEGER NOT NULL DEFAULT 0 CHECK (void IN (0, 1)),
    voided_by     INTEGER REFERENCES command_log (id),
    created_at    TEXT NOT NULL
);

-- Agent 4: one frozen row per week.
CREATE TABLE snapshots (
    id            INTEGER PRIMARY KEY,
    week_end      TEXT NOT NULL UNIQUE,
    stock_value   REAL,
    put_in        REAL,
    got_back      REAL,
    return_pct    REAL,
    spy_shadow    REAL,
    gold_shadow   REAL,
    gold_value    REAL,
    bes_value     REAL,
    total_wealth  REAL,
    goal_share    REAL,
    created_at    TEXT NOT NULL
);

-- Every job writes one row per run.
CREATE TABLE runs (
    id            INTEGER PRIMARY KEY,
    job           TEXT NOT NULL,
    started_at    TEXT NOT NULL,
    ended_at      TEXT,
    status        TEXT NOT NULL CHECK (status IN ('running', 'ok', 'error')),
    cost_usd      REAL NOT NULL DEFAULT 0,
    error         TEXT
);
CREATE INDEX runs_job ON runs (job, started_at);

-- One row per card entry: the history behind the sell triggers and the archive reminder.
CREATE TABLE card_entries (
    id             INTEGER PRIMARY KEY,
    stock_id       INTEGER NOT NULL REFERENCES stocks (id),
    date           TEXT NOT NULL,
    record         TEXT NOT NULL CHECK (record IN ('research', 'fundamental', 'note')),
    who            TEXT NOT NULL CHECK (who IN ('agent_2', 'agent_3', 'user')),
    source         TEXT,
    grade          TEXT CHECK (grade IN ('solid', 'mid', 'weak', 'unclear')),
    lynch_type     TEXT,
    thesis_status  TEXT CHECK (thesis_status IN ('intact', 'broken', 'watch')),
    command_id     INTEGER REFERENCES command_log (id),
    created_at     TEXT NOT NULL
);

CREATE TABLE audits (
    id            INTEGER PRIMARY KEY,
    stock_id      INTEGER REFERENCES stocks (id),
    audit         TEXT NOT NULL CHECK (audit IN ('figure', 'reading', 'sell', 'event')),
    result        TEXT NOT NULL CHECK (result IN ('pass', 'fail', 'not_found')),
    detail        TEXT,                         -- JSON: items, quotes, reasons
    model         TEXT,
    cost_usd      REAL NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

-- Every change I make through a command. `id` is the number shown to me; `/undo` uses it.
CREATE TABLE command_log (
    id            INTEGER PRIMARY KEY,
    command       TEXT NOT NULL,
    args          TEXT NOT NULL DEFAULT '',
    summary       TEXT,                         -- what changed, in plain English
    target_table  TEXT,
    target_id     INTEGER,
    status        TEXT NOT NULL DEFAULT 'done' CHECK (status IN ('done', 'void')),
    voided_by     INTEGER REFERENCES command_log (id),
    created_at    TEXT NOT NULL
);

-- My overrides from Telegram (e.g. `/model`). Append-only: the latest non-void row per key wins;
-- value NULL = back to the default in settings.yaml.
CREATE TABLE settings (
    id            INTEGER PRIMARY KEY,
    key           TEXT NOT NULL,
    value         TEXT,
    command_id    INTEGER REFERENCES command_log (id),
    void          INTEGER NOT NULL DEFAULT 0 CHECK (void IN (0, 1)),
    voided_by     INTEGER REFERENCES command_log (id),
    created_at    TEXT NOT NULL
);

-- The approved subsector list (only with my approval).
CREATE TABLE subsectors (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    sector        TEXT NOT NULL,                -- one of the 11 GICS sectors
    command_id    INTEGER REFERENCES command_log (id),
    created_at    TEXT NOT NULL
);
"""

STEP_2 = """
-- Phase 0 audit fixes (2026-10-04).

-- card_entries.lynch_type gets the same value list as stocks.lynch_type.
-- SQLite cannot add a CHECK to a column, so the table is rebuilt; every row is copied.
CREATE TABLE card_entries_new (
    id             INTEGER PRIMARY KEY,
    stock_id       INTEGER NOT NULL REFERENCES stocks (id),
    date           TEXT NOT NULL,
    record         TEXT NOT NULL CHECK (record IN ('research', 'fundamental', 'note')),
    who            TEXT NOT NULL CHECK (who IN ('agent_2', 'agent_3', 'user')),
    source         TEXT,
    grade          TEXT CHECK (grade IN ('solid', 'mid', 'weak', 'unclear')),
    lynch_type     TEXT CHECK (lynch_type IN ('fast_grower', 'stalwart', 'slow_grower', 'cyclical', 'unprofitable',
                                              'turnaround', 'asset_play')),
    thesis_status  TEXT CHECK (thesis_status IN ('intact', 'broken', 'watch')),
    command_id     INTEGER REFERENCES command_log (id),
    created_at     TEXT NOT NULL
);
INSERT INTO card_entries_new (id, stock_id, date, record, who, source, grade, lynch_type, thesis_status, command_id,
                              created_at)
    SELECT id, stock_id, date, record, who, source, grade, lynch_type, thesis_status, command_id, created_at
    FROM card_entries;
DROP TABLE card_entries;
ALTER TABLE card_entries_new RENAME TO card_entries;

-- Append-only, enforced by the database itself: these rows are never deleted.
-- (A wrong ledger row is marked void with /undo; a card entry is answered with a new dated note.)
CREATE TRIGGER holdings_no_delete BEFORE DELETE ON holdings
BEGIN SELECT RAISE(ABORT, 'holdings is append-only: rows are never deleted (/undo marks a row void)'); END;
CREATE TRIGGER other_assets_no_delete BEFORE DELETE ON other_assets
BEGIN SELECT RAISE(ABORT, 'other_assets is append-only: rows are never deleted (/undo marks a row void)'); END;
CREATE TRIGGER card_entries_no_delete BEFORE DELETE ON card_entries
BEGIN SELECT RAISE(ABORT, 'card_entries is append-only: rows are never deleted'); END;
CREATE TRIGGER command_log_no_delete BEFORE DELETE ON command_log
BEGIN SELECT RAISE(ABORT, 'command_log is append-only: rows are never deleted'); END;

-- Price history is kept: never deleted, never overwritten (a day that is already there is skipped).
CREATE TRIGGER prices_no_delete BEFORE DELETE ON prices
BEGIN SELECT RAISE(ABORT, 'prices: history is never deleted'); END;
CREATE TRIGGER prices_no_update BEFORE UPDATE ON prices
BEGIN SELECT RAISE(ABORT, 'prices: history is never overwritten'); END;
"""

STEP_3 = """
-- Phase 1 (2026-10-05).
-- The out-of-scope label (roadmap section 3, "Agent 3 rules", approach 2; decision 2026-10-05). Empty = in scope.
ALTER TABLE stocks ADD COLUMN out_of_scope TEXT
    CHECK (out_of_scope IN ('bank', 'insurance', 'reit', 'pre_revenue', 'utility'));

-- The one price job keeps split and dividend history next to the close of that day (Yahoo's events).
ALTER TABLE prices ADD COLUMN dividend REAL;
ALTER TABLE prices ADD COLUMN split_ratio REAL;

-- A figure I enter with /data is a `financials` row with source 'user'; /undo marks it void, never deletes it.
ALTER TABLE financials ADD COLUMN command_id INTEGER REFERENCES command_log (id);
ALTER TABLE financials ADD COLUMN void INTEGER NOT NULL DEFAULT 0 CHECK (void IN (0, 1));
ALTER TABLE financials ADD COLUMN voided_by INTEGER REFERENCES command_log (id);

-- The filing (accession number) a card entry is based on: the weekly "is there a new filing?" check compares with it.
ALTER TABLE card_entries ADD COLUMN filing TEXT;

-- What a change replaced (JSON, e.g. the previous status), so /undo can put it back.
ALTER TABLE command_log ADD COLUMN before TEXT;

-- Figures are append-only too: a wrong one I entered is marked void by /undo, never deleted.
CREATE TRIGGER financials_no_delete BEFORE DELETE ON financials
BEGIN SELECT RAISE(ABORT, 'financials is append-only: rows are never deleted (/undo marks a row void)'); END;

CREATE INDEX missing_data_stock ON missing_data (stock_id, figure, year);
CREATE INDEX card_entries_stock ON card_entries (stock_id, date);
"""

STEP_4 = """
-- Phase 2 (2026-10-06).
-- Every AI call: which job, which provider and model, tokens and dollars (a model without a price is counted at the default
-- price and marked estimated). `/spend` adds this up by provider; the dollars also go to the job's `runs` row. Append-only.
CREATE TABLE ai_calls (
    id             INTEGER PRIMARY KEY,
    run_id         INTEGER REFERENCES runs (id),
    stock_id       INTEGER REFERENCES stocks (id),
    job            TEXT NOT NULL,                 -- cheap / strong / auditor (or ping)
    provider       TEXT NOT NULL,
    model          TEXT NOT NULL,
    input_tokens   INTEGER,
    output_tokens  INTEGER,
    cost_usd       REAL,                          -- NULL only when the tokens are unknown
    estimated      INTEGER NOT NULL DEFAULT 0 CHECK (estimated IN (0, 1)),   -- 1 = counted at the default price
    outcome        TEXT NOT NULL DEFAULT 'ok' CHECK (outcome IN ('ok', 'refused', 'cut')),  -- a rejected call is billed too
    created_at     TEXT NOT NULL
);
CREATE INDEX ai_calls_month ON ai_calls (created_at);

CREATE TRIGGER ai_calls_no_delete BEFORE DELETE ON ai_calls
BEGIN SELECT RAISE(ABORT, 'ai_calls is append-only: rows are never deleted'); END;
CREATE TRIGGER ai_calls_no_update BEFORE UPDATE ON ai_calls
BEGIN SELECT RAISE(ABORT, 'ai_calls is append-only: rows are never changed'); END;

-- What the auditor and the AI found on a card entry: the audit row points at the entry it checked.
ALTER TABLE audits ADD COLUMN filing TEXT;

-- The plain request for a missing figure is sent once; if no answer comes it is reminded once (roadmap, "Asking for missing data").
ALTER TABLE missing_data ADD COLUMN asked_at TEXT;
ALTER TABLE missing_data ADD COLUMN reminded_at TEXT;

-- An entry the auditor disagreed with is marked unverified.
ALTER TABLE card_entries ADD COLUMN unverified INTEGER NOT NULL DEFAULT 0 CHECK (unverified IN (0, 1));
"""

STEP_5 = """
-- Phase 3 (2026-10-09). The valuation watch's weekly figures (agent 4 rule 7: they live in the database, not in the card):
-- the price line of the latest card entry moved with the Friday close. `expensive` = PEG > 3 or FCF yield < 1%;
-- 4 weeks in a row → an `expensive` signal and a dated card note.
CREATE TABLE valuations (
    id            INTEGER PRIMARY KEY,
    stock_id      INTEGER NOT NULL REFERENCES stocks (id),
    week_end      TEXT NOT NULL,                -- the Friday
    close         REAL,
    peg           REAL,
    fcf_yield     REAL,
    expensive     INTEGER NOT NULL CHECK (expensive IN (0, 1)),
    card_date     TEXT,                         -- the card entry the figures come from
    created_at    TEXT NOT NULL,
    UNIQUE (stock_id, week_end)
);

CREATE INDEX signals_week ON signals (kind, date);
CREATE INDEX holdings_stock ON holdings (stock_id, date);
"""

STEP_6 = """
-- Phase 4 (2026-10-11). The Eye's list of seen addresses (roadmap, Agent 1 rules 11): a post is new when its address is not
-- here yet. The first run of a site records every address of its sitemap as `baseline` and reads none. `lastmod` is not trusted
-- (it jumps on thousands of old posts on one day), so it is not stored.
CREATE TABLE eye_seen (
    url      TEXT PRIMARY KEY,
    site     TEXT NOT NULL,                     -- the site key: emtia | dragonomi
    seen_at  TEXT NOT NULL,
    how      TEXT NOT NULL CHECK (how IN ('baseline', 'read', 'text_missing', 'glossary', 'gone'))
);
CREATE INDEX eye_seen_site ON eye_seen (site);
"""

STEP_7 = """
-- Phase 4 (2026-10-11), slice D. Tags (roadmap, Agent 1 rules 14–15): `kind` also takes `region` and `other`; a tag has a state
-- (`waiting` = a US-looking company the SEC check did not confirm, I fix it with /tag), whether the company is listed in the US,
-- and a note with the reason. SQLite cannot widen a CHECK, so the table is rebuilt; every row is copied.
CREATE TABLE tags_new (
    id            INTEGER PRIMARY KEY,
    tag           TEXT NOT NULL UNIQUE,         -- the display name as the post writes it (trimmed, Unicode-normalised)
    kind          TEXT CHECK (kind IN ('company', 'commodity', 'sector', 'region', 'other')),
    maps_to       TEXT,                         -- company: ticker · commodity: its name · sector: the GICS sector
    exchange      TEXT,
    country       TEXT,
    sector        TEXT,
    subsector     TEXT,
    source        TEXT CHECK (source IN ('ai', 'user')),
    status        TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'waiting')),
    us_listed     INTEGER CHECK (us_listed IN (0, 1)),
    note          TEXT,
    created_at    TEXT NOT NULL
);
INSERT INTO tags_new (id, tag, kind, maps_to, exchange, country, sector, subsector, source, created_at)
    SELECT id, tag, kind, maps_to, exchange, country, sector, subsector, source, created_at FROM tags;
DROP TABLE tags;
ALTER TABLE tags_new RENAME TO tags;

-- /subsector add can be cancelled by /undo: the row is marked void, never deleted.
ALTER TABLE subsectors ADD COLUMN void INTEGER NOT NULL DEFAULT 0 CHECK (void IN (0, 1));
ALTER TABLE subsectors ADD COLUMN voided_by INTEGER REFERENCES command_log (id);
"""

STEP_8 = """
-- Phase 5 (2026-10-11). The Counter's result (roadmap, Agent 1B rules 6): agents talk only through the database, so agent 2 reads
-- the latest run from here. One run = the rows with one `run_at`; rows are never deleted. Only entities mentioned in the last 7
-- days are stored. A stock that already has a card is stored with no rank and no points.
CREATE TABLE counts (
    id          INTEGER PRIMARY KEY,
    run_at      TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('stock', 'non_us', 'commodity', 'sector')),
    key         TEXT NOT NULL,                  -- stock: the ticker · non_us: the ticker if known, else the tag · commodity: its name · sector: GICS
    label       TEXT,                           -- a name to show
    posts_7d    INTEGER NOT NULL,               -- distinct posts in the last 7 days
    posts_30d   INTEGER NOT NULL,
    rank        INTEGER,                        -- within its kind, 1 = most mentioned; empty for a stock that has a card
    has_card    INTEGER NOT NULL DEFAULT 0 CHECK (has_card IN (0, 1)),
    points      INTEGER CHECK (points BETWEEN 0 AND 2),     -- agent 2's `mentions` score (stocks without a card)
    created_at  TEXT NOT NULL,
    UNIQUE (run_at, kind, key)
);
CREATE INDEX counts_run ON counts (run_at, kind, rank);
"""

STEP_9 = """
-- Phase 5 (2026-10-11), Research (roadmap, Agent 2 rules 8). The stock may not have a row yet when its posts are read, so these tables
-- are keyed by the ticker.
-- What the strong model read in a post about a stock: read once, not again (and `articles.read_deep` is set).
CREATE TABLE readings (
    id          INTEGER PRIMARY KEY,
    article_id  INTEGER NOT NULL REFERENCES articles (id),
    ticker      TEXT NOT NULL,
    tone        TEXT NOT NULL CHECK (tone IN ('positive', 'negative', 'neutral')),
    about       TEXT,                            -- one sentence: what the post says about the company
    kind        TEXT CHECK (kind IN ('event', 'general_comment')),
    quote       TEXT,                            -- word for word from the post; empty when the model's quote was not in the post
    model       TEXT,
    created_at  TEXT NOT NULL,
    UNIQUE (article_id, ticker)
);

-- The news events of the week for a stock (web search), and what became of each.
CREATE TABLE news_events (
    id            INTEGER PRIMARY KEY,
    ticker        TEXT NOT NULL,
    week          TEXT NOT NULL,                 -- ISO week, e.g. 2026-W41
    summary       TEXT NOT NULL,
    event_date    TEXT,
    source_url    TEXT,
    quote         TEXT,
    scope         TEXT CHECK (scope IN ('company_specific', 'general_risk')),
    class         TEXT NOT NULL CHECK (class IN ('serious_negative', 'important_positive', 'other')),
    serious_type  TEXT,                          -- one of the five of the score rules
    status        TEXT NOT NULL CHECK (status IN ('confirmed', 'not_confirmed', 'not_checked')),
    note          TEXT,                          -- why it was not confirmed
    audit_id      INTEGER REFERENCES audits (id),
    created_at    TEXT NOT NULL
);
CREATE INDEX news_events_week ON news_events (ticker, week);

ALTER TABLE stocks ADD COLUMN commodity_checked TEXT;       -- the date the commodity link was looked for (once per stock)
CREATE UNIQUE INDEX scores_week ON scores (stock_id, week);
CREATE UNIQUE INDEX commodity_links_pair ON commodity_links (stock_id, commodity);
"""

STEP_10 = """
-- Phase 6 (2026-10-11). Immediate messages (roadmap, Agent 2 rules 9): each alert is sent once. `key` says what it is about
-- (grade_drop:<card entry>, solid:<card entry>, drop:<signal>, audit:<audit>, spend:<month start>).
CREATE TABLE alerts_sent (
    key       TEXT PRIMARY KEY,
    sent_at   TEXT NOT NULL,
    text      TEXT
);
"""

STEP_11 = """
-- The morning bulletin (2026-10-28; roadmap "Morning bulletin", docs/BULLETIN_PLAN.md slice 5). One row per bulletin sent: the English
-- items the writer produced, the Turkish text I received, its numbered sources and notes, what it cost. A rebuild of the same day
-- (`--force`) marks the old row void; nothing is deleted.
CREATE TABLE bulletins (
    id            INTEGER PRIMARY KEY,
    day           TEXT NOT NULL,                  -- the Turkey date of the bulletin
    window_start  TEXT NOT NULL,                  -- UTC: what it covers
    window_end    TEXT NOT NULL,                  -- UTC: the next bulletin starts here
    english       TEXT NOT NULL,                  -- JSON: the writer's items, with sources and flags
    turkish       TEXT NOT NULL,                  -- the text as it was delivered
    sources       TEXT NOT NULL,                  -- JSON: the numbered links under the text
    notes         TEXT,                           -- JSON list: what was dropped, flagged or could not be fetched
    cost_usd      REAL,
    void          INTEGER NOT NULL DEFAULT 0 CHECK (void IN (0, 1)),
    created_at    TEXT NOT NULL
);
CREATE UNIQUE INDEX bulletins_day ON bulletins (day) WHERE void = 0;
CREATE TRIGGER bulletins_no_delete BEFORE DELETE ON bulletins
BEGIN SELECT RAISE(ABORT, 'bulletins is append-only: rows are never deleted'); END;
"""

STEP_12 = """
-- Companies named in a post's text (2026-10-29; roadmap "Agent 1 rules" 20). Emtia Defteri's own tags are commodities and sectors, never
-- companies, so the Counter could not see the companies the posts talk about. NULL = not asked yet; '[]' = asked, none found.
ALTER TABLE articles ADD COLUMN companies TEXT;
"""

STEP_13 = """
-- Nothing is deleted (fixed rule; codex test of 2026-10-30 found that articles, tags and counts could still lose rows). `UPDATE` stays
-- possible: a tag is corrected with /tag, an article gets its sentence and its companies later. A mistaken row is marked, not removed.
CREATE TRIGGER articles_no_delete BEFORE DELETE ON articles
BEGIN SELECT RAISE(ABORT, 'articles is append-only: rows are never deleted'); END;
CREATE TRIGGER tags_no_delete BEFORE DELETE ON tags
BEGIN SELECT RAISE(ABORT, 'tags is append-only: rows are never deleted'); END;
CREATE TRIGGER counts_no_delete BEFORE DELETE ON counts
BEGIN SELECT RAISE(ABORT, 'counts is append-only: rows are never deleted'); END;
"""

STEP_14 = """
-- The moat of the first thesis (2026-12-11; roadmap 10.6, B1): who the customer is, what keeps rivals out, and whether the filing and
-- the figures show it. Written on the agent 3 entry that carries a new thesis (and on the card reviews); NULL everywhere else.
-- `none` status = no moat shown (the model saw none, or its quote is not in the filing).
ALTER TABLE card_entries ADD COLUMN moat_customer TEXT
    CHECK (moat_customer IN ('consumers', 'businesses', 'governments', 'mixed'));
ALTER TABLE card_entries ADD COLUMN moat_kind TEXT
    CHECK (moat_kind IN ('brand', 'switching_cost', 'network', 'cost_advantage', 'scale', 'licence', 'technology', 'none'));
ALTER TABLE card_entries ADD COLUMN moat_status TEXT CHECK (moat_status IN ('shown', 'claimed', 'none'));
"""

STEP_15 = """
-- An unanswered sell suggestion (2026-12-13; roadmap 10.6, D3; rule 57). One row per question: agent 3 opens it with a sent sell
-- suggestion on a stock I hold; the Wednesday message asks it until I answer. `kept` = "not selling, because …" with the date it is
-- asked again; `closed` = sold (position 0), the trigger is gone, or a new trigger replaced it. Rows are never deleted.
CREATE TABLE sell_questions (
    id             INTEGER PRIMARY KEY,
    stock_id       INTEGER NOT NULL REFERENCES stocks (id),
    trigger        TEXT NOT NULL CHECK (trigger IN ('thesis_broken', 'grade_weak', 'mid_after_solid')),
    opened         TEXT NOT NULL,                  -- the day of the entry that made the suggestion
    card_entry_id  INTEGER REFERENCES card_entries (id),
    status         TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'kept', 'closed')),
    keep_reason    TEXT,                           -- my "because …"
    kept_on        TEXT,
    ask_again      TEXT,                           -- the day it comes back
    keep_command   INTEGER REFERENCES command_log (id),
    closed_on      TEXT,
    closed_why     TEXT CHECK (closed_why IN ('sold', 'trigger_gone', 'replaced')),
    close_command  INTEGER REFERENCES command_log (id),
    created_at     TEXT NOT NULL
);
CREATE INDEX sell_questions_stock ON sell_questions (stock_id, status);
CREATE TRIGGER sell_questions_no_delete BEFORE DELETE ON sell_questions
BEGIN SELECT RAISE(ABORT, 'sell_questions keeps every row: rows are never deleted'); END;
"""

# An automatic watch is local. Only the derived research status is readable by the exporter.
STEP_16 = """
ALTER TABLE stocks ADD COLUMN manual_status TEXT CHECK (manual_status IN ('candidate','archived'));
ALTER TABLE stocks ADD COLUMN auto_watch_from INTEGER REFERENCES command_log(id);
ALTER TABLE stocks ADD COLUMN desk_status TEXT GENERATED ALWAYS AS (coalesce(manual_status, status)) VIRTUAL;
"""

# Nullable links preserve legacy entries without assigning them to guessed runs.
STEP_17 = """
ALTER TABLE runs ADD COLUMN command_id INTEGER REFERENCES command_log(id);
ALTER TABLE card_entries ADD COLUMN run_id INTEGER REFERENCES runs(id);
ALTER TABLE audits ADD COLUMN card_entry_id INTEGER REFERENCES card_entries(id);
CREATE INDEX audits_by_entry ON audits(card_entry_id);
CREATE INDEX entries_by_run ON card_entries(run_id);
ALTER TABLE card_entries ADD COLUMN thesis_stage TEXT CHECK (thesis_stage IN ('new','review'));
ALTER TABLE card_entries ADD COLUMN audit_reason TEXT;
ALTER TABLE card_entries ADD COLUMN company_audit TEXT
    CHECK (company_audit IN ('pass','partial','fail','error','skipped'));
ALTER TABLE card_entries ADD COLUMN moat_reason TEXT;
"""

# Yahoo audit F-03 / F-04: `prices` stays append-only; a later correction is a new row here and readers use the view.
STEP_18 = """
CREATE TABLE price_corrections (
    id          INTEGER PRIMARY KEY,
    symbol      TEXT NOT NULL,
    date        TEXT NOT NULL,
    field       TEXT NOT NULL CHECK (field IN ('close','adj_close','dividend','split_ratio','event_class','void')),
    value       REAL,                              -- the effective number (void: 1 = remove the day, 0 = bring it back)
    text        TEXT CHECK (text IN ('split','distribution','unverified')),   -- event_class only
    status      TEXT NOT NULL CHECK (status IN ('pending','applied')),
    reason      TEXT NOT NULL,                     -- late_fill · provider_revision · wrong_date · weekend_bar · event_class
    old_value   REAL,                              -- what the base row held
    source      TEXT NOT NULL,                     -- yahoo · sec · user
    evidence    TEXT,
    observed_on TEXT NOT NULL,                     -- UTC day the difference was seen (two different days confirm it)
    created_at  TEXT NOT NULL
);
CREATE INDEX price_corrections_key ON price_corrections (symbol, date, field, status, id);
CREATE TRIGGER price_corrections_no_delete BEFORE DELETE ON price_corrections
BEGIN SELECT RAISE(ABORT, 'price_corrections: rows are never deleted'); END;
CREATE TRIGGER price_corrections_no_update BEFORE UPDATE ON price_corrections
BEGIN SELECT RAISE(ABORT, 'price_corrections: rows are never overwritten'); END;

CREATE VIEW prices_effective AS
SELECT p.id, p.symbol, p.date,
       COALESCE((SELECT c.value FROM price_corrections c WHERE c.symbol = p.symbol AND c.date = p.date
                  AND c.field = 'close' AND c.status = 'applied' ORDER BY c.id DESC LIMIT 1), p.close) AS close,
       COALESCE((SELECT c.value FROM price_corrections c WHERE c.symbol = p.symbol AND c.date = p.date
                  AND c.field = 'adj_close' AND c.status = 'applied' ORDER BY c.id DESC LIMIT 1), p.adj_close) AS adj_close,
       p.currency, p.source,
       COALESCE((SELECT c.value FROM price_corrections c WHERE c.symbol = p.symbol AND c.date = p.date
                  AND c.field = 'dividend' AND c.status = 'applied' ORDER BY c.id DESC LIMIT 1), p.dividend) AS dividend,
       CASE WHEN ec.text = 'distribution' THEN NULL
            ELSE COALESCE((SELECT c.value FROM price_corrections c WHERE c.symbol = p.symbol AND c.date = p.date
                  AND c.field = 'split_ratio' AND c.status = 'applied' ORDER BY c.id DESC LIMIT 1), p.split_ratio) END AS split_ratio,
       ec.text AS event_class,
       p.created_at
FROM prices p
LEFT JOIN price_corrections ec ON ec.id = (SELECT MAX(c.id) FROM price_corrections c WHERE c.symbol = p.symbol
                  AND c.date = p.date AND c.field = 'event_class' AND c.status = 'applied')
WHERE COALESCE((SELECT c.value FROM price_corrections c WHERE c.symbol = p.symbol AND c.date = p.date
                 AND c.field = 'void' AND c.status = 'applied' ORDER BY c.id DESC LIMIT 1), 0) = 0;
"""

# Immutable source objects are separate from fetch events and later run reuse.
STEP_19 = """
CREATE TABLE source_records (
    id              INTEGER PRIMARY KEY,
    run_id          INTEGER REFERENCES runs(id),
    stock_id        INTEGER REFERENCES stocks(id),
    ticker          TEXT,
    cik             TEXT,
    source          TEXT NOT NULL,
    kind            TEXT NOT NULL,
    request         TEXT NOT NULL,
    origin          TEXT NOT NULL CHECK (origin IN ('fetched','database','cache','archive','derived','provided')),
    representation  TEXT NOT NULL CHECK (representation IN ('application_json','http_body_decoded')),
    source_date     TEXT,
    period_end      TEXT,
    trading_date    TEXT,
    fetched_at      TEXT,
    created_at      TEXT NOT NULL,
    sha256          TEXT,
    path            TEXT,
    size_bytes      INTEGER,
    status          TEXT NOT NULL CHECK (status IN ('ok','error')),
    error           TEXT,
    code_sha        TEXT,
    code_dirty      INTEGER CHECK (code_dirty IN (0,1)),
    CHECK ((status = 'ok' AND sha256 IS NOT NULL AND path IS NOT NULL AND size_bytes IS NOT NULL)
        OR (status = 'error' AND sha256 IS NULL AND path IS NULL AND size_bytes IS NULL)),
    CHECK (origin = 'fetched' OR fetched_at IS NULL)
);
CREATE INDEX source_records_run ON source_records(run_id);
CREATE INDEX source_records_hash ON source_records(sha256);
CREATE TABLE source_uses (
    id          INTEGER PRIMARY KEY,
    record_id   INTEGER NOT NULL REFERENCES source_records(id),
    run_id      INTEGER REFERENCES runs(id),
    used_at     TEXT NOT NULL,
    role        TEXT NOT NULL,
    origin      TEXT NOT NULL CHECK (origin IN ('fetched','database','cache','archive','derived','provided')),
    details     TEXT
);
CREATE INDEX source_uses_run ON source_uses(run_id);
CREATE INDEX source_uses_record ON source_uses(record_id);
"""

STEP_20 = """
-- Eye scan audit (2026-12-27; docs/DAILY_RADAR_PLAN.md "P1"). Only new tables: nothing existing changes and nothing is backfilled,
-- so a scan from before this step is unknown, never invented. No row is ever deleted; only a scan that is still open is updated.

-- What one scan saw as new, stored once however many scans saw the same addresses (a guard that trips again adds no rows).
CREATE TABLE eye_candidate_sets (
    id      INTEGER PRIMARY KEY,
    digest  TEXT NOT NULL UNIQUE,               -- SHA-256 of the sorted eye_urls ids
    n       INTEGER NOT NULL CHECK (n >= 0),
    data    BLOB NOT NULL                       -- the sorted ids as differences between neighbours, zlib-compressed
);

-- One row per source per pass. NULL = not known (never 0).
CREATE TABLE eye_scans (
    id               INTEGER PRIMARY KEY,
    run_id           INTEGER REFERENCES runs (id),
    site             TEXT NOT NULL,
    triggered_by     TEXT NOT NULL CHECK (triggered_by IN ('scheduled', 'unknown')),
    intended_slot    TEXT,                      -- 'HH:MM' Istanbul, only when the command declared it
    intended_date    TEXT,                      -- only when the pass started close enough to the slot to say which day
    configured_slots TEXT,                      -- settings `hours.eye` as it was at this pass
    accept_many      INTEGER NOT NULL DEFAULT 0 CHECK (accept_many IN (0, 1)),
    created_at       TEXT NOT NULL,             -- when the pass registered this source
    started_at       TEXT,                      -- actual start of this source; NULL = never started
    finished_at      TEXT,                      -- actual end of its reading; NULL = not finished or unknown
    outcome          TEXT NOT NULL CHECK (outcome IN ('not_attempted', 'running', 'complete', 'partial', 'failed')),
    reason           TEXT,                      -- a fixed code, never error text
    http_status      INTEGER,                   -- of the sitemap answer
    sitemap_total    INTEGER,                   -- addresses listed, as listed
    sitemap_unique   INTEGER,
    already_seen     INTEGER,
    candidates       INTEGER,                   -- distinct new addresses
    candidate_set_id INTEGER REFERENCES eye_candidate_sets (id),
    baseline_count   INTEGER,
    UNIQUE (run_id, site)
);
CREATE INDEX eye_scans_site ON eye_scans (site, id);
CREATE INDEX eye_scans_day ON eye_scans (created_at);

-- A new address, once: identity is a hash of the exact address; only scheme, host and path are kept to read.
CREATE TABLE eye_urls (
    id            INTEGER PRIMARY KEY,
    site          TEXT NOT NULL,
    url_key       TEXT NOT NULL,
    safe_url      TEXT NOT NULL,
    first_scan_id INTEGER NOT NULL REFERENCES eye_scans (id),
    first_seen_at TEXT NOT NULL,
    UNIQUE (site, url_key)
);

-- What happened to one address in one scan. An address of the scan's set with no row here was not processed.
CREATE TABLE eye_items (
    id          INTEGER PRIMARY KEY,
    scan_id     INTEGER NOT NULL REFERENCES eye_scans (id),
    url_id      INTEGER NOT NULL REFERENCES eye_urls (id),
    article_id  INTEGER REFERENCES articles (id),
    result      TEXT NOT NULL CHECK (result IN ('read', 'text_missing', 'empty', 'glossary', 'gone', 'failed', 'skipped')),
    reason      TEXT,
    http_status INTEGER,
    recorded_at TEXT NOT NULL,
    UNIQUE (scan_id, url_id)
);
CREATE INDEX eye_items_url ON eye_items (url_id, id);

-- Summaries, company extraction, tag classification, Inbox delivery: one row per change of state. The newest row is the state;
-- no row at all means unknown.
CREATE TABLE eye_processing (
    id         INTEGER PRIMARY KEY,
    run_id     INTEGER REFERENCES runs (id),
    stage      TEXT NOT NULL CHECK (stage IN ('summary', 'companies', 'tags', 'inbox')),
    article_id INTEGER REFERENCES articles (id),
    tag        TEXT,                            -- tags are classified by name, not by article
    status     TEXT NOT NULL CHECK (status IN ('pending', 'started', 'succeeded', 'succeeded_empty', 'failed', 'not_attempted')),
    reason     TEXT,
    will_retry INTEGER CHECK (will_retry IN (0, 1)),
    created_at TEXT NOT NULL,
    CHECK (article_id IS NULL OR tag IS NULL)   -- both NULL = a note about the whole stage of one pass
);
CREATE INDEX eye_processing_article ON eye_processing (stage, article_id, id);
CREATE INDEX eye_processing_tag ON eye_processing (stage, tag, id);
CREATE INDEX eye_processing_run ON eye_processing (run_id);

CREATE TRIGGER eye_candidate_sets_no_delete BEFORE DELETE ON eye_candidate_sets
BEGIN SELECT RAISE(ABORT, 'eye_candidate_sets is append-only: rows are never deleted'); END;
CREATE TRIGGER eye_candidate_sets_no_update BEFORE UPDATE ON eye_candidate_sets
BEGIN SELECT RAISE(ABORT, 'eye_candidate_sets is append-only: rows are never changed'); END;
CREATE TRIGGER eye_scans_no_delete BEFORE DELETE ON eye_scans
BEGIN SELECT RAISE(ABORT, 'eye_scans keeps every scan: rows are never deleted'); END;
CREATE TRIGGER eye_scans_finished_no_update BEFORE UPDATE ON eye_scans WHEN old.finished_at IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'a finished scan is never changed'); END;
CREATE TRIGGER eye_urls_no_delete BEFORE DELETE ON eye_urls
BEGIN SELECT RAISE(ABORT, 'eye_urls is append-only: rows are never deleted'); END;
CREATE TRIGGER eye_urls_no_update BEFORE UPDATE ON eye_urls
BEGIN SELECT RAISE(ABORT, 'eye_urls is append-only: rows are never changed'); END;
CREATE TRIGGER eye_items_no_delete BEFORE DELETE ON eye_items
BEGIN SELECT RAISE(ABORT, 'eye_items is append-only: rows are never deleted'); END;
CREATE TRIGGER eye_items_no_update BEFORE UPDATE ON eye_items
BEGIN SELECT RAISE(ABORT, 'eye_items is append-only: rows are never changed'); END;
CREATE TRIGGER eye_processing_no_delete BEFORE DELETE ON eye_processing
BEGIN SELECT RAISE(ABORT, 'eye_processing is append-only: rows are never deleted'); END;
CREATE TRIGGER eye_processing_no_update BEFORE UPDATE ON eye_processing
BEGIN SELECT RAISE(ABORT, 'eye_processing is append-only: rows are never changed'); END;
"""

STEP_21 = """
-- Eye recovery (docs/DAILY_RADAR_PLAN.md "P1.1"). Only new tables: nothing existing changes and nothing is backfilled. No recorded
-- outcome is rewritten: a later success is a new row here, beside the records of step 20.

-- What an article held before a recovery replaced its text: the first evidence, kept for good.
CREATE TABLE eye_originals (
    article_id   INTEGER PRIMARY KEY REFERENCES articles (id),
    title        TEXT,
    published_at TEXT,
    tags         TEXT,
    full_text    TEXT,
    text_missing INTEGER NOT NULL CHECK (text_missing IN (0, 1)),
    run_id       INTEGER REFERENCES runs (id),
    saved_at     TEXT NOT NULL
);

-- One row per step of a recovery attempt. A 'started' row is committed before the attempt, so a killed process still used it up.
-- Attempts used = 'started' rows minus 'not_sent' rows (the monthly AI limit refused the call: nothing was asked).
CREATE TABLE eye_recovery (
    id         INTEGER PRIMARY KEY,
    run_id     INTEGER REFERENCES runs (id),
    stage      TEXT NOT NULL CHECK (stage IN ('text', 'summary', 'companies', 'tags', 'inbox')),
    article_id INTEGER REFERENCES articles (id),
    tag        TEXT,                            -- tags are classified by name, not by article
    attempt    INTEGER NOT NULL CHECK (attempt >= 0),
    status     TEXT NOT NULL CHECK (status IN ('started', 'succeeded', 'failed', 'closed', 'not_sent', 'exhausted')),
    reason     TEXT,
    created_at TEXT NOT NULL,
    CHECK ((article_id IS NULL) != (tag IS NULL))
);
CREATE INDEX eye_recovery_article ON eye_recovery (stage, article_id, id);
CREATE INDEX eye_recovery_tag ON eye_recovery (stage, tag, id);

CREATE TRIGGER eye_originals_no_delete BEFORE DELETE ON eye_originals
BEGIN SELECT RAISE(ABORT, 'eye_originals is append-only: rows are never deleted'); END;
CREATE TRIGGER eye_originals_no_update BEFORE UPDATE ON eye_originals
BEGIN SELECT RAISE(ABORT, 'eye_originals is append-only: rows are never changed'); END;
CREATE TRIGGER eye_recovery_no_delete BEFORE DELETE ON eye_recovery
BEGIN SELECT RAISE(ABORT, 'eye_recovery is append-only: rows are never deleted'); END;
CREATE TRIGGER eye_recovery_no_update BEFORE UPDATE ON eye_recovery
BEGIN SELECT RAISE(ABORT, 'eye_recovery is append-only: rows are never changed'); END;
"""

STEP_22 = """
-- Daily Radar P2.1 (docs/RADAR_CONTRACT.md). Only new tables: nothing existing changes and nothing is backfilled.

-- The Turkish text of one English sentence, made once. The key is the hash of the sentence: the same sentence is never
-- translated twice, whichever article or model it came from.
CREATE TABLE radar_translations (
    input_hash     TEXT NOT NULL,              -- SHA-256 of the English sentence
    lang           TEXT NOT NULL CHECK (lang = 'tr'),
    text           TEXT NOT NULL,
    model          TEXT NOT NULL,
    prompt_version INTEGER NOT NULL,
    run_id         INTEGER REFERENCES runs (id),
    created_at     TEXT NOT NULL,
    PRIMARY KEY (input_hash, lang)
);

-- One row per step of a translation attempt. A 'started' row is committed before the model is asked. One run translates at a
-- time (a file lock), so a 'started' row with nothing after it was left by a run that died: the next run closes it as
-- 'interrupted'. Tries used = 'started' minus 'not_sent' minus 'interrupted'.
CREATE TABLE radar_translation_log (
    id         INTEGER PRIMARY KEY,
    input_hash TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('started', 'succeeded', 'failed', 'not_sent', 'interrupted')),
    reason     TEXT,
    run_id     INTEGER REFERENCES runs (id),
    created_at TEXT NOT NULL
);
CREATE INDEX radar_translation_log_hash ON radar_translation_log (input_hash, id);
CREATE INDEX radar_translation_log_time ON radar_translation_log (created_at);

-- Radar's money, the number its monthly ceiling is checked against. Before a call its worst case is added ('reserved'); when
-- the real cost is known the difference is added ('settled', usually negative). A call whose cost is never learnt (a killed
-- run, an outage) stays at its worst case, in that month only. `created_at` of both rows is the reservation's.
CREATE TABLE radar_ai_spend (
    id         INTEGER PRIMARY KEY,
    run_id     INTEGER REFERENCES runs (id),
    kind       TEXT NOT NULL CHECK (kind IN ('reserved', 'settled')),
    usd        REAL NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX radar_ai_spend_time ON radar_ai_spend (created_at);

-- What a receiver has acknowledged. The newest row of (target, kind, key) is what it holds; the difference between that and
-- the current view is the next batch. Nothing writes here until a delivery is acknowledged.
CREATE TABLE radar_deliveries (
    id           INTEGER PRIMARY KEY,
    target       TEXT NOT NULL,                -- which receiver (for example dev, prod)
    kind         TEXT NOT NULL CHECK (kind IN ('item', 'day')),
    key          TEXT NOT NULL,
    op           TEXT NOT NULL CHECK (op IN ('upsert', 'remove')),
    hash         TEXT,                         -- of the record as delivered; NULL for a removal
    window_day   TEXT,                         -- the day that decides when the record leaves the window
    batch_id     TEXT NOT NULL,
    delivered_at TEXT NOT NULL,
    CHECK ((op = 'upsert') = (hash IS NOT NULL))
);
CREATE INDEX radar_deliveries_key ON radar_deliveries (target, kind, key, id);

CREATE TRIGGER radar_translations_no_delete BEFORE DELETE ON radar_translations
BEGIN SELECT RAISE(ABORT, 'radar_translations is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_translations_no_update BEFORE UPDATE ON radar_translations
BEGIN SELECT RAISE(ABORT, 'radar_translations is append-only: rows are never changed'); END;
CREATE TRIGGER radar_translation_log_no_delete BEFORE DELETE ON radar_translation_log
BEGIN SELECT RAISE(ABORT, 'radar_translation_log is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_translation_log_no_update BEFORE UPDATE ON radar_translation_log
BEGIN SELECT RAISE(ABORT, 'radar_translation_log is append-only: rows are never changed'); END;
CREATE TRIGGER radar_ai_spend_no_delete BEFORE DELETE ON radar_ai_spend
BEGIN SELECT RAISE(ABORT, 'radar_ai_spend is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_ai_spend_no_update BEFORE UPDATE ON radar_ai_spend
BEGIN SELECT RAISE(ABORT, 'radar_ai_spend is append-only: rows are never changed'); END;
CREATE TRIGGER radar_deliveries_no_delete BEFORE DELETE ON radar_deliveries
BEGIN SELECT RAISE(ABORT, 'radar_deliveries is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_deliveries_no_update BEFORE UPDATE ON radar_deliveries
BEGIN SELECT RAISE(ABORT, 'radar_deliveries is append-only: rows are never changed'); END;
"""

STEP_23 = """
-- Daily Radar E1a (docs/RADAR_ENRICHMENT.md): extracted claims, events, and pauses of a subscription. Only new tables.

-- One row per step of asking about one article. A 'started' row is committed before anything is asked; the 'ok' row carries
-- the answer. The current enrichment of an article is its newest 'ok' row. Tries used = 'started' minus 'not_sent' minus
-- 'interrupted', for the same input, prompt version and schema version.
CREATE TABLE radar_enrichments (
    id             INTEGER PRIMARY KEY,
    article_id     INTEGER NOT NULL REFERENCES articles (id),
    input_hash     TEXT NOT NULL,              -- SHA-256 of what is sent about the article
    prompt_version INTEGER NOT NULL,
    schema_version INTEGER NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('started', 'ok', 'failed', 'not_sent', 'interrupted', 'not_attempted')),
    reason         TEXT,
    model          TEXT,
    article_kind   TEXT,
    answer         TEXT,
    run_id         INTEGER REFERENCES runs (id),
    created_at     TEXT NOT NULL
);
CREATE INDEX radar_enrichments_article ON radar_enrichments (article_id, id);
CREATE INDEX radar_enrichments_time ON radar_enrichments (created_at);

-- What one answer claims, after the code checks. A rejected claim is kept with its reason and never used.
CREATE TABLE radar_claims (
    id            INTEGER PRIMARY KEY,
    enrichment_id INTEGER NOT NULL REFERENCES radar_enrichments (id),
    article_id    INTEGER NOT NULL REFERENCES articles (id),
    ref           TEXT NOT NULL,
    kind          TEXT,
    attribution   TEXT,
    state         TEXT,
    effect        TEXT,
    cause         TEXT,
    metric        TEXT,
    change        TEXT,
    subjects      TEXT NOT NULL,               -- JSON, with the entity keys made by code
    source_name   TEXT,
    source_class  TEXT,
    quote         TEXT,                        -- verbatim from the article
    quote_start   INTEGER NOT NULL,            -- where it starts in the sent text (spaces made plain); -1 = not found
    value_text    TEXT,
    unit          TEXT,
    currency      TEXT,
    period_text   TEXT,
    anchor        TEXT,
    country       TEXT,
    happened_on   TEXT,
    verdict       TEXT NOT NULL CHECK (verdict IN ('accepted', 'flagged', 'rejected')),
    reasons       TEXT NOT NULL,               -- JSON list
    created_at    TEXT NOT NULL
);
CREATE INDEX radar_claims_article ON radar_claims (article_id, enrichment_id);

-- One real-world development. The id is given once and never worked out again.
CREATE TABLE radar_events (
    event_id         TEXT PRIMARY KEY,
    first_article_id INTEGER NOT NULL REFERENCES articles (id),
    created_at       TEXT NOT NULL
);

-- Which claim belongs to which event. 'related' only links; otherwise the newest row of (claim, event) counts, and
-- 'removed' takes the claim out. A wrong link is corrected by a new row.
CREATE TABLE radar_event_claims (
    id         INTEGER PRIMARY KEY,
    event_id   TEXT NOT NULL REFERENCES radar_events (event_id),
    claim_id   INTEGER NOT NULL REFERENCES radar_claims (id),
    relation   TEXT NOT NULL CHECK (relation IN ('first', 'same_report', 'development', 'related', 'removed')),
    decided_by TEXT NOT NULL CHECK (decided_by IN ('code', 'model', 'user')),
    reason     TEXT,
    run_id     INTEGER REFERENCES runs (id),
    created_at TEXT NOT NULL
);
CREATE INDEX radar_event_claims_event ON radar_event_claims (event_id, id);
CREATE INDEX radar_event_claims_claim ON radar_event_claims (claim_id, id);

-- A subscription's limit was reached: nothing is asked of that executor before resume_at.
CREATE TABLE radar_ai_pauses (
    id         INTEGER PRIMARY KEY,
    executor   TEXT NOT NULL,
    resume_at  TEXT NOT NULL,
    reason     TEXT,
    run_id     INTEGER REFERENCES runs (id),
    created_at TEXT NOT NULL
);

CREATE TRIGGER radar_enrichments_no_delete BEFORE DELETE ON radar_enrichments
BEGIN SELECT RAISE(ABORT, 'radar_enrichments is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_enrichments_no_update BEFORE UPDATE ON radar_enrichments
BEGIN SELECT RAISE(ABORT, 'radar_enrichments is append-only: rows are never changed'); END;
CREATE TRIGGER radar_claims_no_delete BEFORE DELETE ON radar_claims
BEGIN SELECT RAISE(ABORT, 'radar_claims is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_claims_no_update BEFORE UPDATE ON radar_claims
BEGIN SELECT RAISE(ABORT, 'radar_claims is append-only: rows are never changed'); END;
CREATE TRIGGER radar_events_no_delete BEFORE DELETE ON radar_events
BEGIN SELECT RAISE(ABORT, 'radar_events is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_events_no_update BEFORE UPDATE ON radar_events
BEGIN SELECT RAISE(ABORT, 'radar_events is append-only: rows are never changed'); END;
CREATE TRIGGER radar_event_claims_no_delete BEFORE DELETE ON radar_event_claims
BEGIN SELECT RAISE(ABORT, 'radar_event_claims is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_event_claims_no_update BEFORE UPDATE ON radar_event_claims
BEGIN SELECT RAISE(ABORT, 'radar_event_claims is append-only: rows are never changed'); END;
CREATE TRIGGER radar_ai_pauses_no_delete BEFORE DELETE ON radar_ai_pauses
BEGIN SELECT RAISE(ABORT, 'radar_ai_pauses is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_ai_pauses_no_update BEFORE UPDATE ON radar_ai_pauses
BEGIN SELECT RAISE(ABORT, 'radar_ai_pauses is append-only: rows are never changed'); END;
"""

STEP_24 = """
-- Daily Radar E1a, Codex adapter (docs/RADAR_CODEX.md). Only new tables.

-- Articles I named: they stay in the queue until answered, so a run that stopped is taken up again without naming them.
CREATE TABLE radar_queue (
    id             INTEGER PRIMARY KEY,
    article_id     INTEGER NOT NULL REFERENCES articles (id),
    prompt_version INTEGER NOT NULL,
    schema_version INTEGER NOT NULL,
    run_id         INTEGER REFERENCES runs (id),
    created_at     TEXT NOT NULL
);

-- What each call to an executor used: how subscription consumption and throughput are measured.
CREATE TABLE radar_executor_calls (
    id                  INTEGER PRIMARY KEY,
    executor            TEXT NOT NULL,
    model               TEXT,               -- what answered; NULL when nothing did
    requested_model     TEXT,
    effort              TEXT,
    purpose             TEXT NOT NULL CHECK (purpose IN ('extract', 'link')),
    articles            INTEGER NOT NULL,
    outcome             TEXT NOT NULL CHECK (outcome IN ('ok', 'failed', 'quota')),
    input_tokens        INTEGER,
    cached_input_tokens INTEGER,
    output_tokens       INTEGER,
    reasoning_tokens    INTEGER,
    seconds             REAL NOT NULL,
    run_id              INTEGER REFERENCES runs (id),
    created_at          TEXT NOT NULL
);
CREATE INDEX radar_executor_calls_time ON radar_executor_calls (created_at);

CREATE TRIGGER radar_queue_no_delete BEFORE DELETE ON radar_queue
BEGIN SELECT RAISE(ABORT, 'radar_queue is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_queue_no_update BEFORE UPDATE ON radar_queue
BEGIN SELECT RAISE(ABORT, 'radar_queue is append-only: rows are never changed'); END;
CREATE TRIGGER radar_executor_calls_no_delete BEFORE DELETE ON radar_executor_calls
BEGIN SELECT RAISE(ABORT, 'radar_executor_calls is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_executor_calls_no_update BEFORE UPDATE ON radar_executor_calls
BEGIN SELECT RAISE(ABORT, 'radar_executor_calls is append-only: rows are never changed'); END;
"""

STEP_25 = """
-- Daily Radar extract.v3 (docs/RADAR_EXTRACT_V3.md). New columns stay NULL on the claims of earlier answers.
ALTER TABLE radar_claims ADD COLUMN development TEXT;     -- claims of one post about one development share it
ALTER TABLE radar_claims ADD COLUMN reading TEXT;         -- 'stated' or 'inferred'
ALTER TABLE radar_claims ADD COLUMN cause_quote TEXT;     -- the passage that states the cause

-- My decisions on entity names. Claims are never rewritten: the newest decision of (kind, name) is applied when they are read.
CREATE TABLE radar_mappings (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL CHECK (kind IN ('commodity', 'company', 'region', 'sector')),
    name       TEXT NOT NULL,               -- the canonical name as written, made into a slug
    decision   TEXT NOT NULL CHECK (decision IN ('same', 'new', 'ignore', 'reset')),
    target_key TEXT,                        -- for 'same': the entity key it is
    note       TEXT,
    decided_by TEXT NOT NULL CHECK (decided_by = 'user'),
    created_at TEXT NOT NULL
);

CREATE TRIGGER radar_mappings_no_delete BEFORE DELETE ON radar_mappings
BEGIN SELECT RAISE(ABORT, 'radar_mappings is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_mappings_no_update BEFORE UPDATE ON radar_mappings
BEGIN SELECT RAISE(ABORT, 'radar_mappings is append-only: rows are never changed'); END;
"""

STEP_26 = """
-- Daily Radar radar.v2 delivery record (docs/RADAR_EXPORT_V2.md). Only a new table: nothing existing changes and nothing is
-- backfilled.

-- What a receiver has acknowledged of radar.v2, like radar_deliveries does for radar.v1. The newest row of (target, kind, key)
-- is what it holds. `children` = the cloud index rows of the record, so that the cost of replacing it is known here.
CREATE TABLE radar_enrich_deliveries (
    id           INTEGER PRIMARY KEY,
    target       TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('event', 'analysis')),
    key          TEXT NOT NULL,
    op           TEXT NOT NULL CHECK (op IN ('upsert', 'remove')),
    hash         TEXT,                         -- of the record as delivered; NULL for a removal
    window_day   TEXT,
    children     INTEGER NOT NULL,
    writes       INTEGER NOT NULL,             -- D1 rows this delivery is expected to have cost
    batch_id     TEXT NOT NULL,
    delivered_at TEXT NOT NULL,
    CHECK ((op = 'upsert') = (hash IS NOT NULL))
);
CREATE INDEX radar_enrich_deliveries_key ON radar_enrich_deliveries (target, kind, key, id);
CREATE INDEX radar_enrich_deliveries_time ON radar_enrich_deliveries (delivered_at);

CREATE TRIGGER radar_enrich_deliveries_no_delete BEFORE DELETE ON radar_enrich_deliveries
BEGIN SELECT RAISE(ABORT, 'radar_enrich_deliveries is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_enrich_deliveries_no_update BEFORE UPDATE ON radar_enrich_deliveries
BEGIN SELECT RAISE(ABORT, 'radar_enrich_deliveries is append-only: rows are never changed'); END;
"""

STEP_27 = """
-- Daily Radar extract.v4 (docs/RADAR_EXTRACT_V4.md). Only new columns, NULL on the claims of earlier answers. Whose measure a
-- change is (`affects`) is kept inside `subjects`.
ALTER TABLE radar_claims ADD COLUMN measure TEXT;         -- what changes, in English, as the model names it
ALTER TABLE radar_claims ADD COLUMN movement TEXT;        -- rises, falls, unchanged, continues, resumes, stops, mixed, unknown
ALTER TABLE radar_claims ADD COLUMN product TEXT;         -- a narrower product than the asset, when the measure is about one
ALTER TABLE radar_claims ADD COLUMN product_relation TEXT; -- subtype, input or derivative of the asset
ALTER TABLE radar_claims ADD COLUMN market TEXT;          -- the country or area the measure is about
ALTER TABLE radar_claims ADD COLUMN compared_to TEXT;     -- what the change is measured against
"""

# (number, SQL). Append new steps at the end; never edit a merged step.
STEPS: list[tuple[int, str]] = [
    (1, STEP_1),
    (2, STEP_2),
    (3, STEP_3),
    (4, STEP_4),
    (5, STEP_5),
    (6, STEP_6),
    (7, STEP_7),
    (8, STEP_8),
    (9, STEP_9),
    (10, STEP_10),
    (11, STEP_11),
    (12, STEP_12),
    (13, STEP_13),
    (14, STEP_14),
    (15, STEP_15),
    (16, STEP_16),
    (17, STEP_17),
    (18, STEP_18),
    (19, STEP_19),
    (20, STEP_20),
    (21, STEP_21),
    (22, STEP_22),
    (23, STEP_23),
    (24, STEP_24),
    (25, STEP_25),
    (26, STEP_26),
    (27, STEP_27),
]


def latest(steps: list[tuple[int, str]] | None = None) -> int:
    steps = STEPS if steps is None else steps
    return steps[-1][0] if steps else 0
