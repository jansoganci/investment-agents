# Daily Radar E1a — Codex CLI executor

Runs the extraction of [E1a](RADAR_ENRICHMENT.md) with `codex exec` on the ChatGPT subscription the Codex CLI is logged in to.
Python prepares the batches, Codex only reads and answers, Python checks and writes, Hermes would schedule (not set up).

**Built and tested against mocks only. No real model call has been made. It is off.**

## Three switches and one gate

| `settings.yaml` | Value now | Meaning |
|---|---|---|
| `radar.enrich.enabled` | `false` | nothing is asked |
| `radar.enrich.executor` | `none` | `codex` chooses this executor |
| `radar.enrich.since` | `null` | no article is taken by itself |
| `radar.enrich.codex.usage_confirmed` | `false` | **gate:** stays `false` until it is confirmed that this use of the subscription is allowed |

While the gate is `false` not even `codex --version` is run.

## One call

```text
codex exec --json --ephemeral --ignore-user-config --ignore-rules --sandbox read-only --cd <empty folder>
           --output-schema <schema> --output-last-message <file> --disable <24 features> -c <13 settings> -
stdin:  the batch, as JSON (untrusted data)
```

The exact list is `DISABLED` and `CONFIG` in `shared/radar/codex.py`.

| Requirement | How | Limit |
|---|---|---|
| No separately billed API | the process gets only `PATH`, `HOME`, `CODEX_HOME`, locale, `TMPDIR`: no key can reach it; a login other than ChatGPT is refused before asking; user config is ignored, so it cannot point Codex at another provider | — |
| No paid fallback | the run has one executor | — |
| No credit purchase | a reached limit only pauses | **credits are an account setting** (below) |
| No token handling | the login files are never opened or copied; `codex login status` is read and its output is not shown | — |
| Model cannot reach the machine | shell, file, web, app, plugin and agent tools are switched off | two code-mode tools are still *described* to the model; they answer "host is disabled" |
| Read-only sandbox | `--sandbox read-only` | forbids writing, **not reading**: the switched-off tools are what protect files |
| Nothing else is sent | config, rules, skills, project docs off | `AGENTS.md` in the Codex home cannot be switched off, so it is refused |
| No new tool by itself | only the versions in `VERIFIED` run (0.165.0) | an upgrade stops enrichment until `codex-check` passes and the version is added |

A call whose events show a command, a file change, a web search or an MCP call is thrown away.

## codex-check

```bash
uv run python -m shared.radar codex-check
```

Runs the installed CLI with the same command line against a local stand-in for OpenAI, with a made-up login in a throwaway
folder. No model is asked and the real login is not touched. It checks: version and login text, the answer and token counts,
that planted config, skill and parent-folder files are not sent, that a model asking to read a file gets nothing, and that a
limit pauses. It passed with 0.165.0 **on Linux**; with the switches removed it fails, as it should. On the Air (macOS) it has
not run yet. Run it there before the gate is opened.

## Queue, batches, resume

- **Queue:** articles saved from `since` on, plus those named with `--ids` (kept in `radar_queue`), minus those answered. A
  run with `--ids` asks about those only; a plain run takes the whole queue.
- **Batch:** `batch_size` (5) articles and about `batch_max_chars` of text per question. One bad entry fails its own article;
  an unusable answer fails the batch; a failed article is asked alone, 20 hours later, three tries in all.
- **Never twice:** an article with the same input, prompt and schema version is not asked again.
- **Interrupted:** a run that died leaves `started` rows; the next run gives the try back and takes them up.
- **Limit:** a row in `radar_ai_pauses` until the reset time Codex names, else `quota_wait_hours` (4). Then it resumes.
- **Login or version problem:** nothing is asked, no try is counted.

## Consumption

Each call is one row in `radar_executor_calls`: articles, outcome, input, cached, output and reasoning tokens, seconds.
`enrich-report` sums them. Event linking asks one call per question, not batched. Codex does not report how much of the plan's quota a call used, so that is read from the ChatGPT
usage page before and after a measured batch.

## Before the first real call (needs its own approval)

1. Confirm that automated use of the subscription through `codex exec` is allowed by OpenAI's current terms. The official pages
   could not be opened from the development machine.
2. In the ChatGPT account, keep credit auto-reload off and hold no credits you do not want spent: after the plan's limit Codex
   can use credits, and no code here can stop that.
3. Run `codex-check` on the Air. If `~/.codex` holds `AGENTS.md`, give Radar its own home (`radar.enrich.codex.home`) and run
   `codex login` with `CODEX_HOME` set to it (same subscription).
4. Set `usage_confirmed`, `enabled`, `executor: codex`; keep `since: null` and start with `--ids` and a small `--limit`.

A login stored in the OS keyring (not the default) is not seen by `codex exec`, because user config is ignored; the run then
reports that the login is not accepted.
