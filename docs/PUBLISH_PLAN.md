# PUBLISH_PLAN — the weekly export goes live in Decision Desk by itself

Status: **plan only (leg 1), 2026-12-05.** Nothing is built until the owner says "uygula". Written from `main` at `81327cc`
(investment-agents, PR #15 merged) and decision-desk `main` at `2800a95` (PR #38 merged).

Goal: after each weekly export (`docs/EXPORT_PLAN.md`, Hermes jobs 8 and 9) the Air copies the JSON files into the decision-desk
repo, commits and pushes them, and Cloudflare Pages puts them on `/analiz/` — no hand merge. The `/analiz/` page reads these real
files instead of its sample data.

## 0. Decisions taken in this plan (defaults; change any by saying so)

1. **Direct push of data files to decision-desk `main`, no PR** (section 1 explains why). Only the folder
   `veri/analiz/candidates/` may change; anything else stops the push.
2. **Data path:** decision-desk `veri/analiz/candidates/` (served as `/veri/analiz/candidates/`, behind the same Cloudflare Access
   e-mail lock as the rest of the site). The page's `<meta name="analiz-kaynak">` points there.
3. **Auth:** a GitHub **deploy key with write access on decision-desk only**, kept in the Air's `~/.ssh/` (never in a repo, never
   in `.env`, never sent to Telegram or Hermes chat).
4. **Where it runs:** the Air, in a clone used only for publishing: `~/investment-agents-data/decision-desk-publish/` (outside
   Drive, like the database). It is never edited by hand.
5. **Command:** `python -m shared.export --publish`, run by Hermes right after jobs 8 and 9. It also runs by hand.
6. **Commit identity:** a fixed bot name `investment-agents export` and a GitHub noreply address — never the owner's name or e-mail.
7. The sample data stays in `site/analiz/ornek/` (for tests and screenshots); the page no longer reads it.

## 1. Why direct push and not a bot PR with auto-merge

| | A. Direct push, data only (**recommended**) | B. Bot branch + PR + auto-merge |
|---|---|---|
| Fits decision-desk today | Yes: its `AGENTS.md` already lets the Cursor analysis agent push `veri/` straight to `main` after `dogrula` passes. We add a second, narrower writer (`veri/analiz/` only). | Its CI already has a "yalnız veri" check for `bot/` branches, so half of it exists. |
| Possible on this repo | Yes. | **No, not really:** decision-desk is private on the free plan — branch protection and rulesets are refused (HTTP 403, checked 2026-12-05), and GitHub auto-merge needs a protected branch with required checks. The bot would have to merge its own PR through the API, which is a direct push with extra steps. |
| Moving parts on the Air | git + ssh key | git + token with PR and merge rights + API calls (`gh` is not installed) |
| Safety gates | local allowlist check, path guard, `node araclar/dogrula.mjs` before the push; Pages runs `dogrula` again and keeps the old site if it fails | the same, plus CI before merge |

The gates of A are the same checks CI would run, done before the push. So A is recommended.

## 2. What `--publish` does (investment-agents, `shared/export/publish.py`)

Order, each step stops the run with one clear line (that line reaches Telegram; silence means all is well):

1. **Read** every `*.json` in `drive.export_dir()` (`Export/candidates/`). Check each again with `allowlist.check` /
   `allowlist.check_index` — a file that is not exactly the contract is never copied (second lock after the writer's).
2. **Update the clone:** `git -C <clone> pull --ff-only origin main`. If that fails (the clone was touched by hand, or history
   changed), stop: "publish: the decision-desk clone cannot fast-forward". Nothing is reset or forced.
3. **Copy** the files into `<clone>/veri/analiz/candidates/` (temp file, then rename). Copy only; a file is never deleted there.
4. **No-op check:** `git status --porcelain -- veri/analiz/candidates` empty → stop silently. Nothing changed = no commit, no
   deploy. (The exporter already skips writing when the run is the same and never rewrites a `final: true` week, so a repeat run
   finds nothing to do.)
5. **Path guard:** `git add veri/analiz/candidates`, then `git diff --cached --name-only` must list only
   `veri/analiz/candidates/*.json`. Anything else → `git reset` (unstage), stop.
6. **Decision Desk's own check:** `node araclar/dogrula.mjs` in the clone. Fails → restore the folder
   (`git checkout -- veri/analiz/candidates` + `git clean` of that folder only), stop with dogrula's first error line.
7. **Commit:** `veri: yatırım analizi 2026-W49 (geçici)` or `(final)`; with backfill, `veri: yatırım analizi geçmiş haftalar`.
8. **Push:** `git push origin HEAD:main`. Rejected (someone pushed in between) → `pull --ff-only` once, run steps 5–6 again,
   push again. Still rejected → stop; the commit stays local and the next run pushes it (step 2 fast-forwards over it, step 4 sees
   nothing new, so a leftover local commit is pushed first — `publish` checks `git status -sb` for "ahead" before step 4).
9. A `runs` row (`job = publish`) records ok / error like every job.

**Monday final overwrite:** Sunday 12:00 pushes week W with `final: false`; Monday 00:05 the exporter rewrites W with
`final: true` → the file differs → a second commit for the same week. At most two data commits (two deploys) a week. A final
week never changes again, so it is never pushed again.

**Failure catch-up:** nothing is queued. Every run publishes whatever is in Drive and not yet in the repo, so a failed Sunday
publish is done by the Monday one (or by hand: `python -m shared.export --publish`).

**What can never leave:** only the files the exporter wrote, only the contract fields (`allowlist.py`). No holdings, wealth,
portfolio, `points`, `posts_30d`, keys. The publish step reads no database at all — only the JSON files.

## 3. Changes

### 3.1 investment-agents (one branch, one PR)

| Path | Change |
|---|---|
| `shared/export/publish.py` | section 2 (uses `subprocess` for `git` and `node`; no new dependency) |
| `shared/export/__main__.py` | `--publish` |
| `settings.yaml` | `export.publish_clone: ~/investment-agents-data/decision-desk-publish`, `export.publish_path: veri/analiz/candidates` |
| `tests/export/test_publish.py` | a local bare repo as "GitHub" and a fake `dogrula` script: no-op on no change, path guard, allowlist refusal, dogrula failure restores, push rejected then retried, ahead-commit pushed, final overwrite = second commit |
| `docs/SCHEDULE.md` | jobs 8 and 9: command becomes `… --sunday && … --publish` / `… --final && … --publish` |
| `docs/EXPORT_PLAN.md` | status line + a pointer here |

### 3.2 decision-desk (one branch, one PR, the owner merges)

| Path | Change |
|---|---|
| `site/analiz/index.html` | `<meta name="analiz-kaynak" content="/veri/analiz/candidates/">` |
| `araclar/dogrula.mjs` | a check for `veri/analiz/candidates/`: `schema` 1, `sample` false, file name = `week`, only the contract fields (same lists as `allowlist.py`), forbidden names nowhere (`points`, `posts_30d`, `holdings` …), `index.weeks` complete and in order with a file each, `latest.json` = the newest week's file. An empty or missing folder is fine. |
| `AGENTS.md` (Deploy) + `PLAN.md` (Step 11 note) | name the second direct writer: the Investment Agents export on the Air may push only `veri/analiz/candidates/*.json` to `main`, after `dogrula` passes; deploy key write-only on this repo; never anything else. |
| `ANALIZ_PLANI.md` | "Gerçek veriyi bağlamanın yolları": the chosen way, pointer to this plan |

Until the first push the page shows its existing "Yatırım Analizi verisi okunamadı." box (already handled in `analiz.js`).

## 4. Rollout (after both PRs are merged)

Owner steps are marked **U**; Claude writes the exact commands in the PR description.

1. **U, Air terminal (not Telegram):** `ssh-keygen -t ed25519 -f ~/.ssh/decision_desk_publish -N ""` and a `~/.ssh/config` entry
   `Host github-dd` → `HostName github.com`, `IdentityFile ~/.ssh/decision_desk_publish`, `IdentitiesOnly yes`.
2. **U, GitHub:** decision-desk → Settings → Deploy keys → add the `.pub` file, tick "Allow write access".
3. **U, Air:** `git clone git@github-dd:jansoganci/decision-desk.git ~/investment-agents-data/decision-desk-publish` and check
   `node --version` (Node 22; if missing, install it once from nodejs.org).
4. Air: `git pull --ff-only` in production; `python -m shared.export --backfill` (if not done yet) then
   `python -m shared.export --publish` by hand → one commit, the site rebuilds, `/analiz/` shows the real weeks.
5. Hermes: change jobs 8 and 9 to the new commands (`docs/SCHEDULE.md`).

## 5. Rule check

- investment-agents `AGENTS.md`: agents only suggest (unchanged) · "no code is written on the Air" — the Air writes data commits
  only, into another repo · "the code does not know Hermes" — `--publish` runs by hand · secrets never committed — the key lives
  in `~/.ssh/`, outside every repo · every code change needs the owner's yes — this plan is that request.
- decision-desk `AGENTS.md`: "everything else goes through PRs the owner merges" — the only exception added is
  `veri/analiz/candidates/`, written into its `AGENTS.md` by the PR the owner merges · no secrets in the repo · repo stays private ·
  every number has a source and period (`sources`, `run_at`, `window_from` / `window_to` are in each file).

## 6. Risks

| Risk | Answer |
|---|---|
| The key leaks | Deploy key = one repo only; delete it in GitHub Settings → Deploy keys and make a new one. It cannot read or write any other repo or the account. |
| A bad file goes live | allowlist check, path guard, local `dogrula`, then Pages runs `dogrula` again and keeps the old site on failure. |
| The Cursor agent and the Air push at the same moment | Different folders; a rejected push pulls (fast-forward) and retries once. |
| The Air is off on Sunday / Monday | Nothing is lost: the next run publishes everything not yet in the repo. |
| A wrong week is pushed | Fix it in Drive (`--week`), run `--publish`; or the owner reverts the commit. History is never rewritten. |

## 7. Undo

Hermes jobs back to the old commands; remove the deploy key; the owner reverts the decision-desk PR (the page reads the sample again)
and, if wanted, removes `veri/analiz/` with a normal commit.
