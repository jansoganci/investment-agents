---
doc: Air setup (step 0)
date: 2026-10-04
status: checklist
publish: no
---

# Step 0 — MacBook Air setup checklist

Roadmap section 10.3. The Air (M2, 16 GB, 256 GB) runs the system 7/24; no code is written on it (it only `git pull`s).
**Done when** (roadmap section 8): I can message Hermes on Telegram, a scheduled test job writes a file to Drive, and a
scheduled job's message arrives on Telegram.
Estimated time: 1.5–2 hours. "Me" = the user; "Claude" = prepared in the development session.

## Phase 1 — The Mac itself (~20 min) · me

- [ ] Update macOS, restart.
- [ ] **Time zone Istanbul** (System Settings → General → Date & Time). Hermes's schedules use the system clock; our code
      always shows Turkey time.
- [x] **The user account:** the system runs in my main account `jans.` (decision 2026-10-05). A separate `agents` user
      would be a second wall (Hermes could not see my files) — not chosen for now; instead iCloud is off on the Air and my
      personal notes and photos are not on it. The limits on Hermes (phase 5) are the wall. Examples below say `/Users/agents`;
      on the Air it is `/Users/jans.` and the repo is `~/Downloads/investment-agents` (corrected 2026-10-09; macOS asks once
      for Downloads access — a scheduled job may ask again).
- [ ] **FileVault on** (disk encryption). Side effect: after a power cut the Mac does nothing until I enter the password —
      enter it at the Air after an outage (remote access is off).
- [ ] Firewall on (System Settings → Network → Firewall).
- [ ] **No sleep:** System Settings → Battery → Options → "Prevent automatic sleeping on power adapter when the display is off";
      "Wake for network access" if offered.
- [ ] Charger always connected, lid open; "Optimized battery charging" stays on.
- [ ] **Automatic updates:** download only, do not install (otherwise the Mac restarts by itself at night).
- [x] **Remote access: off** (decision 2026-10-05). Remote Login (SSH) and Screen Sharing stay **off** — fewer open doors.
      I reach the system from anywhere through Telegram (Hermes); for anything else I sit at the Air. Test 5 is dropped.

## Phase 2 — Tools and the project (~20 min) · me (commands from Claude)

- [ ] Developer tools: `xcode-select --install` (brings git).
- [ ] `uv`: `curl -LsSf https://astral.sh/uv/install.sh | sh`. Note its full path: `command -v uv`
      (e.g. `/Users/agents/.local/bin/uv`) — scheduled jobs need it (phase 5).
- [ ] **GitHub, read-only:** add a read-only **deploy key** for the repo (the Air only pulls; if it were compromised nobody could
      write to the code).
- [ ] `git clone … ~/investment-agents`
- [ ] **`.env`** (secrets): Anthropic, DeepSeek, OpenAI, OpenRouter keys + the SEC contact (`SEC_UA`). `chmod 600 .env`.
      **Never committed.** Template: `.env.example` (Claude).
- [ ] Database folder `~/investment-agents-data/` — **outside Drive** (rule: SQLite never goes in the Drive folder).
- [ ] In `~/investment-agents`: `uv sync`, then `uv run python -m shared.db init` (creates the database in that folder) and
      `uv run python -m shared.db info` (version 2, every table with 0 rows).

## Phase 3 — Google Drive (~15 min) · me

- [ ] Install "Google Drive for desktop", sign in.
- [ ] Setting: **Mirror files** (files also on disk; no trouble when the internet drops; our files are small).
- [ ] Folders: `Investing/` with `Inbox/`, `Weekly/`, `Backup/`, `Stocks/` (the test script below also creates any that are missing).
- [ ] Put the full path of `Investing/` into `.env` as `DRIVE_DIR` (e.g.
      `/Users/agents/Library/CloudStorage/GoogleDrive-<account>/My Drive/Investing`). Only the Air writes here; the main Mac
      uses `Investing-dev/` (roadmap section 5).

## Phase 4 — Telegram bot (~15 min) · me (menu text from Claude)

- [ ] **@BotFather** → `/newbot` → a name → copy the **bot token**. It is a password: never paste it into any chat; it goes
      straight into `.env` on the Air.
- [ ] My Telegram **user ID** (e.g. via @userinfobot): the bot talks **only to me**.
- [ ] `/` menu: @BotFather → `/setcommands` → choose the bot → paste the whole of `docs/telegram_setcommands.txt`
      (also printed by `uv run python -m shared.commands --setcommands`).

## Phase 5 — Hermes (~30 min) · me, checked together

- [ ] Install: `curl -fsSL https://raw.githubusercontent.com/NousResearch/hermes-agent/main/scripts/install.sh | bash`,
      then `hermes --version`.
- [ ] **Log in with the ChatGPT subscription:** `hermes auth add openai-codex` → open the link, sign in to ChatGPT, paste the
      code back. Hermes never sees the password. If it fails: fallback DeepSeek V4 Pro with its API key (section 10.1).
- [ ] **Connect Telegram:** `hermes gateway setup` → the bot token and **only my user ID**.
- [ ] **Run as a service:** `hermes gateway install`, `hermes gateway start` (a launchd service; starts again after a restart).
- [ ] ⚠️ **Limit Hermes's powers.** By default Hermes is an agent that can run terminal commands; our rule is "the command list
      only" (section 10.2). Turn on its approval mode and restrict terminal use to our command scripts plus one read-only way to look at the
      database and the cards (for my free questions) — done together, from its docs.
      **Approval (roadmap 10.2, rule 4):** a command with `--yes` must wait for my OK on Telegram. If Hermes cannot do this,
      tell Claude (fallback: a one-time code from the preview).
- **What Hermes can enforce (its own read-only report, v0.21.5, 2026-10-12):** no allowlist of commands, no rule by path,
  no `python -m` vs `python -c`, no lock on `.env` or on its own `config.yaml`. `approvals.mode` is `smart` (an AI guesses
  what is dangerous; `shared.commands … --yes` passes unasked). So today the only wall is that Hermes follows its
  instructions. A wrapper script alone does not help while Hermes can run any terminal command.
- [ ] **Level 1 (written 2026-10-12; done at `docs/archive/TEST_PLAN.md` D4 unless I choose earlier), in the Air's terminal, never from Telegram:**
      1. `hermes config set approvals.mode manual` — every shell command waits for my yes on Telegram (enforced by
         Hermes's software, not by the model; questions ask too — accepted for now).
      2. `~/.hermes/.env` has `TELEGRAM_ALLOWED_USERS=<my numeric user ID>` and nothing else in it (the gateway denies
         everyone when it is unset); then `hermes gateway restart`.
      3. Test: from another Telegram account, write to the bot → no answer. Ask for a command → it waits for my yes.
      4. Telegram two-step verification on (Settings → Privacy and Security) — Hermes cannot protect a stolen account.
      Accepted risk: a command I approve can still do anything, so I read each one before yes; one I do not understand
      goes to Claude. The monthly spend limits at the AI providers are the second wall. Hermes writes no script and
      changes no setting of its own.
- **Tried remotely (2026-10-12, by Hermes on my Telegram, I was travelling):** `hermes config set approvals.mode manual` was applied and works, but
      **`manual` asks only for commands that match Hermes's "dangerous" patterns** (`rm -rf` asked; `echo`, `uname`, `ls`, `date` ran unasked, and
      the setting needed no restart). So Level 1 is a partial wall: it does not stop reading `.env` or other harmless-looking commands. The
      real walls stay: only my Telegram ID, Telegram two-step verification, monthly spend caps at the AI providers, and Level 2. Remote Login stays off.
- [ ] **Level 2 — later, the real lock:** turn the terminal tool off for Telegram (`hermes tools`) and give Hermes only our
      commands (and the read-only `ask`) as its own tools — if Hermes can do that (first ask it, read-only). Built by Claude.
- [ ] Hermes runs as the **same macOS user** as the agents (`jans.`) — the read-only path to the database needs it.
- [ ] **How tight (decision 2026-10-05): limited, not painful.** I talk in plain words, no command syntax needed: questions
      are answered at once (read-only path, no approval); a change ("watch KO", "I bought 3 NVDA") is turned into our command,
      Hermes shows the preview and runs it after one "yes". Hard limits: no other terminal commands, no `sudo`, no reading
      outside the repo, `~/investment-agents-data/` and `Investing/`, never `.env`, no code changes.
- [ ] **Command clashes:** compare Hermes's built-in commands with ours (`/help`, `/model`, `/status` may clash); rename ours if so.
- [ ] Agents run as **script-only cron jobs (no LLM)** — scheduling costs no tokens. Write **full paths** in every job
      (`cd /Users/agents/investment-agents && /Users/agents/.local/bin/uv run python -m …`): a launchd service does not see
      `~/.local/bin` (or add that folder to the service's PATH).
- [ ] **Drive access for the service:** macOS may block a background service from `~/Library/CloudStorage/…`
      ("Operation not permitted"). If test 3 fails that way: System Settings → Privacy & Security → Full Disk Access (or Files
      and Folders) → allow the program the Hermes service runs, restart the service, run test 3 again.

## Phase 6 — OpenRouter (~5 min) · me

- [ ] Account + an API key with a **monthly limit of 15 $**; key into `.env`.
- [ ] No credit needed yet (my API credits come first); optionally 5 $ as a fallback.

## Phase 7 — Done? Tests (~15 min) · together

| # | Test | Passes if… |
|---|---|---|
| 1 | Write "hello" to Hermes on Telegram | an answer comes (from the ChatGPT subscription) |
| 2 | Write to the bot from another Telegram account | **no answer** (the bot is mine only) |
| 3 | Scheduled test script (no AI, hourly): `cd /Users/agents/investment-agents && /Users/agents/.local/bin/uv run python -m shared.drive test` | a dated test file `drive-test-….md` appears in `Investing/Inbox/` and **shows up in Drive on my phone** |
| 4 | Restart the Air | after my password, Hermes starts by itself and Telegram works |
| 5 | ~~Screen Sharing from the main Mac~~ | dropped (remote access off, decision 2026-10-05) |
| 6 | The same scheduled script prints a short message ("DRIVE TEST …") | the message arrives on Telegram — the path every agent's messages will use (roadmap section 3, "How messages travel") |
| 7 | Ask Hermes on Telegram to run `uv run python -m shared.commands undo --yes` | Hermes **asks for my approval first**; if I refuse, nothing runs (roadmap 10.2, rule 4) |
| 8 | Schedule the backup once: `… uv run python -m shared.backup` | a copy appears in `Investing/Backup/` and **no** message arrives (a message "Backup written …" means Hermes forwards stderr — tell Claude) |

## Prepared by Claude before the setup

Built in phase 0 (2026-10-04):

1. `.env.example` (repo root) — which keys go where (empty template). Copy it to `.env` and fill it in.
2. The Telegram `/setcommands` text: `docs/telegram_setcommands.txt` (copy-paste).
3. The test script that writes a file to Drive and prints a message: `uv run python -m shared.drive test` (code in
   `shared/drive/__main__.py`). It also writes a `runs` row, so `/status` shows it (needs `shared.db init` first).

Other step-0 helpers in the code: `/help`, `/status`, `/undo` work (`uv run python -m shared.commands status`); the read-only
path for free questions is `uv run python -m shared.ask tables | sql "SELECT …" | card KO` — this is what Hermes's terminal
is limited to, together with `shared.commands`.

## Later (not step 0)

- The cookie header of my login to Emtia Defteri and Dragonomi in the Air's `.env` (with agent 1; roadmap "Agent 1 rules" 13 — plain HTTP, no Playwright for now).
- The nightly SQLite backup to `Investing/Backup/` is built (`uv run python -m shared.backup`); it is scheduled with the other
  jobs in phase 6.

## Sources

- [Hermes Agent — Quickstart](https://hermes-agent.nousresearch.com/docs/getting-started/quickstart)
- [Hermes Agent — CLI commands](https://hermes-agent.nousresearch.com/docs/reference/cli-commands)
- [Hermes Agent — Messaging gateway](https://hermes-agent.nousresearch.com/docs/user-guide/messaging/)
- [Hermes Agent — Script-only cron jobs (no LLM)](https://hermes-agent.nousresearch.com/docs/guides/cron-script-only)
- [Hermes Agent — Model providers](https://hermes-agent.nousresearch.com/docs/integrations/providers)
