# SCHEDULE — what runs when on the Air (Turkey time)

Decided 2026-10-11 (roadmap, "Agent 2 rules" 9; times in `settings.yaml` `hours`). Hermes runs these as **script-only jobs** (no model
involved; `docs/AIR_SETUP.md` phase 7). A job's printed text is delivered to Telegram; **no output = no message**. Our code does not
know Hermes: every line below also runs by hand.

Every command is run from the production folder `~/Downloads/investment-agents` with the full path of `uv`
(`/Users/jans./.local/bin/uv run python -m …`).

| # | Job | When | Command | Prints (so reaches Telegram) |
|---|---|---|---|---|
| 1 | Prices | every day 03:00 | `python -m shared.prices` | only an error |
| 2 | Backup | every day 04:00 | `python -m shared.backup` | nothing when all is well |
| 3 | Eye | 07:00, 13:00, 20:00 | `python -m agents.eye` | the first-run baseline, pages cut by the paywall, **"the login cookie has probably expired" when the last 5 pages in a row were cut (decision 2026-10-12)**, failures, a block. Since step 20 one `WARNING` block lists what a pass could not read or process (also before an error) |
| 4 | Alerts | every hour at :05 | `python -m shared.alerts` | only new alerts (grade drop of a holding, new solid, drop alert, auditor disagreement, OpenRouter spend) |
| 5 | Sunday chain | Sunday 09:00 | `python -m shared.sunday` | the Sunday summary |
| 6 | Morning bulletin (`docs/BULLETIN_PLAN.md`) | weekdays **08:10** (`10 8 * * 1-5`; it takes about 3.5 minutes, so the text arrives about 08:14) | `python -m shared.bulletin` | the bulletin in Turkish, about 6–9 thousand characters: the scheduler delivers it as 2–3 messages with (n/N) labels, a header and a footer (Air test T1). A second run on the same day prints the saved text again (`--force` builds it anew); a failed writer sends the figures with a warning and saves nothing. About 0.105 $ a day |
| 7 | Open items | **Wednesday 20:00** (`0 20 * * 3`) | `python -m shared.open_items` | the list of everything that waits for me (my decision, 2026-11-01); code only, no model; "nothing open" is sent too; never cut (Hermes sends a long one in parts) |
| 8 | Export (Sunday) (`docs/EXPORT_PLAN.md`) | **Sunday 12:00** (`0 12 * * 0`) | `python -m shared.export --sunday && python -m shared.export --publish` | nothing when all is well; only an error. Writes this week's file (`final: false`) into Drive `Export/candidates/` if the Sunday chain finished `ok`; silent when the chain is still running or failed |
| 9 | Export (final) | **Monday 00:05** (`5 0 * * 1`) | `python -m shared.export --final && python -m shared.export --publish` | nothing when all is well; only an error. Writes the week that just ended with `final: true` (the chain's Counter run, else the week's last ok Counter run, else `no_run`). `--publish` then pushes what changed to decision-desk `veri/analiz/candidates/` (`docs/PUBLISH_PLAN.md`); silent when nothing changed |
| 10 | Radar sync (**scheduled**, Hermes job `radar-sync`, owner's report 2026-12-30; [RADAR_SYNC.md](RADAR_SYNC.md#scheduled-sync-package-e); with `radar.enrich_sync.after_sync` it also sends `radar.v2`, off) | 07:45, 13:45, 20:45 (`45 7,13,20 * * *`) | `python -m shared.radar sync --target prod --quiet` | nothing when all is well; an error, a reached daily limit or a token near its end |

**Lengths:** the bulletin about 3–4 minutes (the writer model thinks for about 2.5 of them); the Eye takes up to about 35 minutes (it waits 20–30 seconds between pages); the Sunday chain about 30–60 minutes (Research
reads and searches for up to 10 stocks, agent 3 asks SEC). The Eye's 07:00 pass ends before 09:00. Do not start the chain by hand while
another pass of the same job runs.

**Sunday and Wednesday (2026-11-01):** Sunday is the analysis (failures, candidates, card changes, agent 3's notes, mentions, portfolio, spend, one line "Open items: N"; on the first Sunday of a month also the comparison block, in January also the yearly block, rule 65); everything that waits for me (sell suggestions waiting for my answer first (rule 57), missing figures, tags, documents for non-US companies, unclear grades, archive reminders, what was resolved) comes on Wednesday 20:00. Neither message is cut.

**Order inside the Sunday chain:** Counter → Research (agent 2) → Analysis (agent 3, new filings) → Portfolio (agent 4) → the summary. A step
that fails is named at the top of the summary and the next ones still run. The agents' own messages are not sent separately.

**The Eye's records (database step 20).** `python -m agents.eye.report today|week|errors` reads what the passes did; it writes nothing and
asks no one. `week` is today and the 6 days before. To label a scheduled pass, its command takes `--scheduled --slot 07:00` (13:00, 20:00);
**not added to Hermes yet** (needs its own approval). Without them a pass is unlabelled: it never counts as
scheduled coverage, and the slot stays unknown. Remove the
flags from Hermes before any rollback to an older program. Upgrade and rollback: [plan section 6](DAILY_RADAR_PLAN.md#6-p1-as-built).

**Retries (database step 21).** The same Eye pass also takes up, at most three times each, what an earlier pass recorded as cut, empty or
failed; no extra command or Hermes change. A cut article waits until the site gives a full page again, so renewing the cookie is enough.
Limits and switch: `settings.yaml` `eye.recovery`. [Plan section 7](DAILY_RADAR_PLAN.md#7-p11--recovery-as-built).

## Before the first scheduled run (once)

1. On the Air: `git pull`, then `uv run python -m shared.db upgrade` (the database must reach version 10).
2. `.env`: `EMTIA_COOKIE`, `DRAGONOMI_COOKIE` (checked on a computer with `python -m agents.eye.session_check` first), `ANTHROPIC_API_KEY`
   (Research's web search runs only on Anthropic), `SEC_UA`, `DRIVE_DIR`.
3. Run each job by hand once and read what it prints: prices, backup, **the Eye (the first run only records the sites' addresses as seen
   and reads nothing)**, alerts, then the Sunday chain after a week of Eye passes (the Counter and Research need posts).
4. Only then register the five jobs with Hermes. After a restart of the Air check that the jobs start again, and that `/status` shows a job
   left `running` for more than an hour and a backup older than 36 hours.

## What needs real data before it can be judged

The Counter and Research have only been tested on stand-in data. After the first week of Eye passes: `python -m agents.counter`, then
`python -m agents.research` (it spends about 0.1–0.3 $ a stock), then read a card and the weekly report in Drive. The score thresholds are
starting values (`settings.yaml` `counter:`; roadmap "Score rules"); adjust them after the first weeks.
