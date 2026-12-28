"""The Codex CLI as an executor, on the ChatGPT subscription it is already logged in to (`codex exec`, one process per call).

What keeps it from spending money or reaching this machine, each verified against Codex 0.165.0 (docs/RADAR_CODEX.md):

- No API key can reach the process: it gets only the variables in `KEPT_ENV`. A login that is not ChatGPT is refused before
  anything is asked (`codex login status`). The login files are never opened here.
- No fallback and no purchase: a reached limit raises `QuotaExhausted`, and that is all.
- No tools: the switches in `DISABLED` and `CONFIG`, and a copy of the model's catalog entry without its tool fields, leave no
  tool in the request at all, so one call is one model request. The read-only sandbox alone would not protect files: it forbids
  writing, not reading.
- No default model: the model and the reasoning effort come from settings.yaml, and what answered is recorded.
- The user's config, rules, skills and instructions are not sent. An AGENTS.md in the Codex home would be, so it is refused.
- Only a version this was verified with is run. A newer CLI may switch on a new tool by itself.

Article text is untrusted: it reaches the model as JSON data on stdin, the answer is checked against a schema and then by the
code checks, and only Python writes the database."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from shared.radar.executor import Answer, Failed, NotSent, QuotaExhausted

VERIFIED = ("0.165.0",)                 # run `python -m shared.radar codex-check` before adding one
KEPT_ENV = ("PATH", "HOME", "CODEX_HOME", "LANG", "LC_ALL", "TMPDIR", "TZ")
DISABLED = ("apps", "browser_use", "browser_use_external", "browser_use_full_cdp_access", "code_mode_host", "computer_use", "goals",
            "guardian_approval", "hooks", "image_generation", "in_app_browser", "multi_agent", "plugin_sharing", "plugins",
            "remote_plugin", "shell_snapshot", "shell_tool", "skill_mcp_dependency_install", "skill_search", "sleep_tool",
            "tool_suggest", "unbounded_connection_retries", "unified_exec", "view_image", "workspace_dependencies")
CONFIG = ('web_search="disabled"', 'approval_policy="never"', "project_doc_max_bytes=0", "include_permissions_instructions=false",
          "include_environment_context=false", "include_collaboration_mode_instructions=false", "include_apps_instructions=false",
          "skills.include_instructions=false", "skills.bundled.enabled=false", 'history.persistence="none"',
          "analytics.enabled=false", "tools.experimental_request_user_input.enabled=false", "agents.enabled=false")
INSTRUCTION_FILES = ("AGENTS.md", "AGENTS.override.md")
# fields of a model's catalog entry that bring tools with them, and the value that brings none
TOOLLESS = {"tool_mode": None, "apply_patch_tool_type": None, "experimental_supported_tools": [], "multi_agent_version": None}
REROUTED = re.compile(r"model rerouted: (\S+) -> (\S+)")
# item types of `codex exec --json` that mean something was executed or reached; with the switches above none may appear
ACTED = ("command_execution", "file_change", "mcp_tool_call", "web_search", "collab_tool_call")


def environment(home: str | None) -> dict:
    env = {name: os.environ[name] for name in KEPT_ENV if os.environ.get(name)}
    if home:
        env["CODEX_HOME"] = str(Path(home).expanduser())
    return env


def arguments(command: str, *, work: Path, schema: Path, instructions: Path, catalog: Path, out: Path, model: str,
              effort: str) -> list[str]:
    """The one command line used, also by `codex-check`."""
    argv = [command, "exec", "--json", "--color", "never", "--ephemeral", "--ignore-user-config", "--ignore-rules",
            "--skip-git-repo-check", "--sandbox", "read-only", "--cd", str(work), "--output-schema", str(schema),
            "--output-last-message", str(out)]
    for feature in DISABLED:
        argv += ["--disable", feature]
    for item in (*CONFIG, f"model_instructions_file={json.dumps(str(instructions))}",
                 f"model_catalog_json={json.dumps(str(catalog))}", f"model_reasoning_effort={json.dumps(effort)}"):
        argv += ["-c", item]
    return argv + ["--model", model, "-"]               # the request is read from stdin


def run_process(argv: list[str], text: str, env: dict, timeout: float, cwd: Path) -> tuple[int, str, str]:
    """(exit code, stdout, stderr). The whole process group is ended on a timeout or an interrupt."""
    process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                               encoding="utf-8", errors="replace", env=env, cwd=cwd, start_new_session=True)
    try:
        out, err = process.communicate(text, timeout=timeout)
    except BaseException:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
        process.communicate()
        raise
    return process.returncode, out, err


def reset_time(message: str, now: datetime | None = None) -> datetime | None:
    """"… try again at 3:05 PM." or "… at Dec 29th, 2026 3:05 PM." (this machine's time) → UTC; else None."""
    found = re.search(r"try again at (?:(\w{3}) (\d{1,2})(?:st|nd|rd|th), (\d{4}) )?(\d{1,2}):(\d{2}) ([AP]M)", message, re.I)
    if not found:
        return None
    month, day, year, hour, minute, half = found.groups()
    local = (now or datetime.now(timezone.utc)).astimezone()
    hour = int(hour) % 12 + (12 if half.upper() == "PM" else 0)
    try:
        if month:
            date = datetime.strptime(f"{month} {day} {year}", "%b %d %Y")
            return datetime(date.year, date.month, date.day, hour, int(minute)).astimezone(timezone.utc)
        at = local.replace(hour=hour, minute=int(minute), second=0, microsecond=0, tzinfo=None).astimezone()
    except ValueError:
        return None
    return (at if at > local else at + timedelta(days=1)).astimezone(timezone.utc)


def events_of(stdout: str) -> list[dict]:
    out = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            out.append(event)
    return out


def problem_of(messages: str) -> Exception:
    """The error a failed call becomes."""
    text = messages.lower().replace("’", "'")
    if any(mark in text for mark in ("model is not supported", "model_not_found", "model does not exist", "not have access to model")):
        return NotSent("the chosen model is not available to this account: " + " ".join(messages.split())[:200])
    if any(mark in text for mark in ("usage limit", "usage_limit", "out of credits", "spend cap", "429 too many requests")):
        return QuotaExhausted("the Codex usage limit is reached", resume_at=reset_time(messages))
    if any(mark in text for mark in ("401", "not logged in", "sign in again", "log in again", "refresh token")):
        return NotSent("the Codex login is not accepted; log in again on this machine")
    return Failed("codex failed: " + " ".join(messages.split())[:200])


class CodexExecutor:
    name = "codex"
    billing = "subscription"

    def __init__(self, settings: dict, run=run_process):
        self.settings = settings
        self._run = run
        self._problem: tuple[str | None] | None = None
        self._entry: dict | None = None

    @property
    def effort(self) -> str:
        return str(self.settings.get("effort") or "")

    def model(self, conn=None) -> str:
        """The model asked for."""
        return f"codex:{self.settings.get('model') or 'not set'}"

    def _home(self) -> Path:
        return Path(self.settings.get("home") or os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()

    def _ask_cli(self, *args: str) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory(prefix="radar-codex-") as work:
            return self._run([self.settings["command"], *args], "", environment(self.settings.get("home")), 60, Path(work))

    def _check(self) -> str | None:
        if not self.settings.get("usage_confirmed"):
            return ("Codex is not enabled: radar.enrich.codex.usage_confirmed is false until it is confirmed that this use of "
                    "the subscription is allowed.")
        for name in ("model", "effort"):
            if not self.settings.get(name):
                return f"radar.enrich.codex.{name} is not set. Codex's default is never used."
        if not shutil.which(self.settings["command"]):
            return f"'{self.settings['command']}' is not installed or not on PATH."
        try:
            code, out, err = self._ask_cli("--version")
            text = f"{out}\n{err}"
            version = next(iter(re.findall(r"\b\d+\.\d+\.\d+\b", text)), "unknown")
            if code or version not in VERIFIED:
                return (f"Codex CLI {version} is not verified (verified: {', '.join(VERIFIED)}). Run "
                        "`python -m shared.radar codex-check` and add it only if it passes.")
            code, out, err = self._ask_cli("login", "status")
            text = f"{out}\n{err}"
        except (OSError, subprocess.TimeoutExpired) as error:
            return f"Codex could not be started: {type(error).__name__}."
        if code or "Logged in using ChatGPT" not in text:          # the output is not shown: it can hold part of a key
            return "Codex is not logged in with the ChatGPT subscription. Nothing was asked."
        found = [name for name in INSTRUCTION_FILES if (self._home() / name).exists()]
        if found:
            return (f"{self._home()} holds {', '.join(found)}, which Codex would send with every request. Set "
                    "radar.enrich.codex.home to a folder of its own and log in there.")
        return self._find_model()

    def _find_model(self) -> str | None:
        """Take the chosen model's entry from the CLI's catalog. No model is asked. A listed model can still be refused by the
        account: that is only seen at the first real call."""
        wanted = self.settings["model"]
        try:
            code, out, _ = self._ask_cli("debug", "models", "-c", 'model_provider="openai"')
            entries = {entry.get("slug"): entry for entry in json.loads(out)["models"]}
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError, AttributeError) as error:
            return f"Codex's model list could not be read: {type(error).__name__}."
        if code or wanted not in entries:
            known = ", ".join(sorted(name for name in entries if name))
            return f"Codex does not list the model '{wanted}' (it lists: {known}). Nothing else is used in its place."
        self._entry = {**entries[wanted], **TOOLLESS}
        return None

    def problem(self) -> str | None:
        if self._problem is None:
            self._problem = (self._check(),)
        return self._problem[0]

    def ask(self, system: str, payload: str, max_tokens: int, *, schema: dict, run=None, conn=None) -> Answer:
        """`max_tokens` is not used: the CLI has no such switch."""
        if problem := self.problem():
            raise NotSent(problem)
        with tempfile.TemporaryDirectory(prefix="radar-codex-") as folder:
            base = Path(folder)
            work = base / "work"                             # the model's working folder stays empty
            work.mkdir()
            (base / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
            (base / "instructions.md").write_text(system, encoding="utf-8")
            (base / "catalog.json").write_text(json.dumps({"models": [self._entry]}), encoding="utf-8")
            out = base / "answer.json"
            argv = arguments(self.settings["command"], work=work, schema=base / "schema.json",
                             instructions=base / "instructions.md", catalog=base / "catalog.json", out=out,
                             model=self.settings["model"], effort=self.effort)
            try:
                code, stdout, stderr = self._run(argv, payload, environment(self.settings.get("home")),
                                                 self.settings["timeout_seconds"], work)
            except subprocess.TimeoutExpired as error:
                raise Failed("codex did not answer in time") from error
            except OSError as error:
                raise NotSent(f"codex could not be started: {type(error).__name__}") from error
            text = out.read_text(encoding="utf-8") if out.exists() else ""

        events = events_of(stdout)
        items = [e["item"] for e in events if e.get("type", "").startswith("item.") and isinstance(e.get("item"), dict)]
        if acted := sorted({i.get("type") for i in items if i.get("type") in ACTED}):
            raise Failed(f"the model acted ({', '.join(acted)}): the answer is thrown away. Check the isolation with codex-check.",
                         content=True)
        if code or any(e.get("type") == "turn.failed" for e in events):
            messages = [e.get("message") for e in events if e.get("type") == "error"]
            messages += [(e.get("error") or {}).get("message") for e in events if e.get("type") == "turn.failed"]
            raise problem_of(" ".join(dict.fromkeys(m for m in messages if m)) or stderr)
        if not text.strip():
            raise Failed("codex gave no answer")
        usage = next((e.get("usage") or {} for e in reversed(events) if e.get("type") == "turn.completed"), {})
        # Codex names a model only when the server reports another one than it was asked for
        other = next((found for i in items if (found := REROUTED.search(str(i.get("message") or "")))), None)
        return Answer(text, f"codex:{other.group(2)}" if other else self.model(), usage.get("input_tokens"),
                      usage.get("cached_input_tokens"), usage.get("output_tokens"), usage.get("reasoning_output_tokens"),
                      asked=self.model(), effort=self.effort)
