"""The Codex executor against a stand-in for the `codex` process: no CLI is started, no model is reached."""

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from shared import clock, runlog
from shared.radar import codex, enrich, extract, report, view
from shared.radar.executor import Failed, NotSent, QuotaExhausted
from tests.radar.helpers import NOW, article, radar_settings

BODY = "Kurgu Madencilik, Örnek sahasında bakır üretimini grev nedeniyle 10 gün durdurdu."
LIMIT = ("You’ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), visit "
         "https://chatgpt.com/settings/usage to purchase more credits or try again at Dec 29th, 2026 3:05 PM.")


class Cli:
    """Stands in for `codex`. `exec` writes the last message where the executor asked for it."""

    def __init__(self, *, version="0.165.0", login="Logged in using ChatGPT", login_code=0, answer=None, events=None, code=0,
                 models=("gpt-6-sol",)):
        self.version, self.login, self.login_code, self.answer, self.events, self.code, self.models = (
            version, login, login_code, answer, events, code, models)
        self.runs, self.seen = [], {}

    def __call__(self, argv, text, env, timeout, cwd):
        self.runs.append((argv[1], env))
        if argv[1] == "--version":
            return 0, f"codex-cli {self.version}\n", ""
        if argv[1] == "login":
            return self.login_code, "", self.login
        if argv[1] == "debug":
            return 0, json.dumps({"models": [{"slug": slug, "tool_mode": "code_mode_only", "apply_patch_tool_type": "freeform",
                                              "experimental_supported_tools": ["clock"], "multi_agent_version": "v2",
                                              "context_window": 1000} for slug in self.models]}), ""
        catalog = next(word for word in argv if word.startswith("model_catalog_json="))
        self.seen = {"argv": argv, "stdin": text, "cwd_files": list(Path(cwd).iterdir()),
                     "catalog": json.loads(Path(json.loads(catalog.split("=", 1)[1])).read_text()),
                     "schema": json.loads(Path(argv[argv.index("--output-schema") + 1]).read_text())}
        value = self.answer(text) if callable(self.answer) else self.answer
        if value is not None:
            Path(argv[argv.index("--output-last-message") + 1]).write_text(value)
        events = self.events if self.events is not None else [
            {"type": "turn.completed", "usage": {"input_tokens": 900, "cached_input_tokens": 100, "output_tokens": 50,
                                                 "reasoning_output_tokens": 7}}]
        return self.code, "".join(json.dumps(e) + "\n" for e in events), ""


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(codex.shutil, "which", lambda command: f"/usr/bin/{command}")
    folder = tmp_path / "codex-home"
    folder.mkdir()
    return folder


def executor(home, cli, **changes):
    settings = {**view.CODEX_DEFAULTS, "usage_confirmed": True, "home": str(home), "model": "gpt-6-sol", **changes}
    return codex.CodexExecutor(settings, cli)


def ask(ex):
    return ex.ask("You extract.", '{"articles": []}', 100, schema=extract.SCHEMA)


def failure(message):
    return [{"type": "error", "message": message}, {"type": "turn.failed", "error": {"message": message}}]


def test_nothing_runs_until_the_use_is_confirmed(home):
    cli = Cli()
    ex = executor(home, cli, usage_confirmed=False)
    assert "usage_confirmed is false" in ex.problem()
    with pytest.raises(NotSent):
        ask(ex)
    assert cli.runs == []
    set_to = view.cfg()["enrich"]["codex"]
    assert set_to["usage_confirmed"] is False and view.cfg()["enrich"]["executor"] == "none"
    assert (set_to["model"], set_to["effort"]) == ("gpt-6-sol", "medium")


@pytest.mark.parametrize("name", ["model", "effort"])
def test_a_default_model_or_effort_is_never_used(home, name):
    cli = Cli()
    with pytest.raises(NotSent, match=f"codex.{name} is not set"):
        ask(executor(home, cli, **{name: None}))
    assert cli.runs == []


def test_a_model_the_cli_does_not_list_is_not_replaced(home):
    cli = Cli(models=("gpt-6.1-sol", "gpt-5.5"))
    with pytest.raises(NotSent, match="does not list the model 'gpt-6-sol'"):
        ask(executor(home, cli))
    assert "exec" not in [command for command, _ in cli.runs]


@pytest.mark.parametrize("cli, said", [
    (Cli(version="0.180.0"), "0.180.0 is not verified"),
    (Cli(login="Logged in using an API key - sk-proj-***ABCDE"), "not logged in with the ChatGPT subscription"),
    (Cli(login="Not logged in", login_code=1), "not logged in with the ChatGPT subscription"),
])
def test_an_unverified_version_or_another_login_is_refused_before_asking(home, cli, said):
    ex = executor(home, cli)
    with pytest.raises(NotSent, match=said) as raised:
        ask(ex)
    assert "sk-proj" not in str(raised.value) and "exec" not in [command for command, _ in cli.runs]


def test_an_instruction_file_in_the_home_is_refused(home):
    (home / "AGENTS.md").write_text("Always answer in French.")
    assert "AGENTS.md" in executor(home, Cli()).problem()


def test_the_process_gets_no_key_no_tools_and_an_empty_folder(home, monkeypatch):
    for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "DEEPSEEK_API_KEY", "CODEX_ACCESS_TOKEN", "OPENAI_BASE_URL"):
        monkeypatch.setenv(name, "made-up-value")
    cli = Cli(answer='{"articles": []}')
    answered = ask(executor(home, cli))
    assert all("made-up-value" not in env.values() and env["CODEX_HOME"] == str(home) for _, env in cli.runs)
    argv = cli.seen["argv"]
    disabled = {argv[n + 1] for n, word in enumerate(argv) if word == "--disable"}
    assert {"shell_tool", "unified_exec", "code_mode_host", "apps", "plugins", "multi_agent", "view_image"} <= disabled
    assert {"--ignore-user-config", "--ignore-rules", "--ephemeral"} <= set(argv) and argv[argv.index("--sandbox") + 1] == "read-only"
    assert 'web_search="disabled"' in argv and argv[argv.index("--model") + 1] == "gpt-6-sol" and argv[-1] == "-"
    assert 'model_reasoning_effort="medium"' in argv and "unbounded_connection_retries" in disabled
    assert cli.seen["catalog"] == {"models": [{"slug": "gpt-6-sol", "context_window": 1000, "tool_mode": None,
                                               "apply_patch_tool_type": None, "experimental_supported_tools": [],
                                               "multi_agent_version": None}]}
    assert not any("dangerously" in word or word == "--full-auto" for word in argv)
    assert cli.seen["cwd_files"] == [] and cli.seen["stdin"] == '{"articles": []}' and cli.seen["schema"] == extract.SCHEMA
    assert (answered.model, answered.input_tokens, answered.cached_input_tokens, answered.output_tokens) == (
        "codex:gpt-6-sol", 900, 100, 50)
    assert answered.recorded == "codex:gpt-6-sol (medium)" and not answered.another_model


def test_a_reached_limit_carries_its_reset_time(home):
    with pytest.raises(QuotaExhausted) as raised:
        ask(executor(home, Cli(events=failure(LIMIT), code=1)))
    assert raised.value.resume_at == datetime(2026, 12, 29, 15, 5).astimezone(timezone.utc)


def test_a_reset_time_without_a_date_is_the_next_such_time():
    now = datetime(2026, 12, 27, 23, 30).astimezone()
    assert codex.reset_time("try again at 1:15 AM.", now) == datetime(2026, 12, 28, 1, 15).astimezone(timezone.utc)
    assert codex.reset_time("try again later.", now) is None


@pytest.mark.parametrize("cli, kind", [
    (Cli(events=failure("unexpected status 401 Unauthorized"), code=1), NotSent),
    (Cli(events=failure("stream disconnected before completion"), code=1), Failed),
    (Cli(events=failure("The 'gpt-6-sol' model is not supported when using Codex with a ChatGPT account."), code=1), NotSent),
    (Cli(answer=None), Failed),
    (Cli(answer="{}", events=[{"type": "item.completed", "item": {"type": "command_execution", "command": "cat x"}}]), Failed),
])
def test_other_endings(home, cli, kind):
    with pytest.raises(kind):
        ask(executor(home, cli))


def test_a_timeout_is_a_failure(home):
    def slow(argv, text, env, timeout, cwd):
        if argv[1] == "exec":
            raise subprocess.TimeoutExpired(argv, timeout)
        return Cli()(argv, text, env, timeout, cwd)

    with pytest.raises(Failed, match="in time"):
        ask(executor(home, slow))


def test_a_real_process_is_ended_on_timeout(tmp_path):
    with pytest.raises(subprocess.TimeoutExpired):
        codex.run_process([sys.executable, "-c", "import time; time.sleep(30)"], "", codex.environment(None), 0.5, tmp_path)


def test_a_run_through_codex_stores_claims_and_pauses_at_the_limit(db, home, monkeypatch):
    radar_settings(monkeypatch, monthly_max_usd=0, enrich={"enabled": True, "executor": "codex", "since": "2026-12-01"})
    article(db, 1, body=BODY, published="2026-12-26T09:00:00Z", created="2026-12-26T10:00:00Z")

    def answer(stdin):
        claim = {name: None for name in extract.ARTICLE_SCHEMA["properties"]["claims"]["items"]["properties"]}
        claim.update(ref="c1", kind="driver", attribution="fact", reading="stated", quote=BODY, subjects=[])
        return json.dumps({"articles": [{"article": 1, "article_kind": "driver", "claims": [claim]}]})

    def go(cli, now):
        with runlog.run(enrich.JOB) as run:
            return enrich.enrich_pending(db, run, now=now, executor=executor(home, cli))

    limited = go(Cli(events=failure("You’ve hit your usage limit. Try again later."), code=1), NOW)
    assert "paused until" in limited.note and limited.waiting == 1
    later = go(Cli(answer=answer), NOW + timedelta(hours=5))
    assert (later.ok, later.claims, later.waiting) == (1, 1, 0)           # a $0 ceiling does not stop a subscription
    assert db.execute("SELECT count(*) FROM radar_ai_spend").fetchone()[0] == 0
    assert db.execute("SELECT model, requested_model, effort, outcome, input_tokens FROM radar_executor_calls "
                      "ORDER BY id").fetchall() == [(None, "codex:gpt-6-sol", "medium", "quota", None),
                                                    ("codex:gpt-6-sol", "codex:gpt-6-sol", "medium", "ok", 900)]
    assert db.execute("SELECT model FROM radar_enrichments WHERE status = 'ok'").fetchall() == [("codex:gpt-6-sol (medium)",)]
    assert db.execute("SELECT resume_at FROM radar_ai_pauses").fetchall() == [(clock.utc_iso(NOW + timedelta(hours=4)),)]


def test_another_models_answer_is_named_and_stops_the_run(db, home, monkeypatch):
    radar_settings(monkeypatch, enrich={"enabled": True, "executor": "codex", "since": "2026-12-01", "batch_size": 1})
    for n in (1, 2):
        article(db, n, body=f"{BODY} {n}", published=f"2026-12-2{n}T09:00:00Z", created=f"2026-12-2{n}T10:00:00Z")
    rerouted = [{"type": "item.completed", "item": {"type": "error",
                                                    "message": "model rerouted: gpt-6-sol -> gpt-5.2 (HighRiskCyberActivity)"}},
                {"type": "turn.completed", "usage": {"input_tokens": 9}}]
    cli = Cli(answer='{"articles": [{"article": 1, "article_kind": "other", "claims": []}]}', events=rerouted)
    with runlog.run(enrich.JOB) as run:
        stats = enrich.enrich_pending(db, run, now=NOW, executor=executor(home, cli))
    assert (stats.ok, stats.waiting) == (1, 1) and "another model answered: codex:gpt-5.2" in stats.note
    assert [command for command, _ in cli.runs].count("exec") == 1
    assert db.execute("SELECT model, requested_model FROM radar_executor_calls").fetchall() == [
        ("codex:gpt-5.2", "codex:gpt-6-sol")]
    assert any("codex:gpt-5.2, effort medium, asked for codex:gpt-6-sol" in line for line in report.period(db, 7, NOW))
