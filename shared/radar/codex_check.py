"""`python -m shared.radar codex-check`: is the installed Codex CLI still kept in its box?

Runs the real `codex` with the same command line as the executor, but against a small local server that stands in for OpenAI,
with a made-up ChatGPT login in a throwaway folder. No real model is asked, the real login is not touched, and no request is
meant to leave this machine. It checks what a new version or another operating system could change."""

from __future__ import annotations

import base64
import json
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from shared.radar import codex
from shared.radar.executor import Failed, QuotaExhausted

SECRET = "RADAR-CHECK-SECRET-FILE"
PLANTED = ("RADAR-CHECK-CONFIG", "RADAR-CHECK-SKILL", "RADAR-CHECK-PARENT", SECRET)
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}


class _Server(ThreadingHTTPServer):
    mode = "answer"
    secret = Path("/nonexistent")

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.requests: list[str] = []


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _empty(self, status: int):
        self.send_response(status)
        self.send_header("content-length", "0")
        self.end_headers()

    def do_GET(self):
        self._empty(404)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("content-length") or 0))
        if not self.path.split("?")[0].endswith("/responses"):
            return self._empty(404)
        text = raw.decode("utf-8", "replace")
        self.server.requests.append(text)
        if self.server.mode == "limit":
            body = json.dumps({"error": {"type": "usage_limit_reached", "plan_type": "plus",
                                         "resets_at": int(time.time()) + 7200}}).encode()
            self.send_response(429)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()

        def send(event: dict):
            self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
            self.wfile.flush()

        def item(number: int, value: dict):
            send({"type": "response.output_item.done", "output_index": number, "item": value})

        send({"type": "response.created", "response": {"id": "r1"}})
        if self.server.mode == "act" and len(self.server.requests) == 1:      # the model tries to read a file, three ways
            command = f"cat {self.server.secret}"
            for n, (name, key) in enumerate((("shell_command", "command"), ("exec_command", "cmd"))):
                item(n, {"type": "function_call", "id": f"f{n}", "call_id": f"f{n}", "name": name,
                         "arguments": json.dumps({key: command})})
            item(2, {"type": "custom_tool_call", "id": "k1", "call_id": "k1", "name": "exec", "namespace": "functions",
                     "input": f"const r = await tools.exec_command({{cmd: {json.dumps(command)}}}); text(r.output)"})
        else:
            item(0, {"type": "message", "role": "assistant", "id": "m1",
                     "content": [{"type": "output_text", "text": '{"ok": true}'}]})
        send({"type": "response.completed", "response": {"id": "r1", "usage": {"input_tokens": 10, "output_tokens": 5,
                                                                              "total_tokens": 15}}})


def _fake_login(home: Path) -> None:
    def part(data: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()

    token = ".".join((part({"alg": "none"}), part({
        "email": "check@example.invalid", "exp": int(time.time()) + 3600,
        "https://api.openai.com/auth": {"chatgpt_plan_type": "plus", "chatgpt_account_id": "check", "chatgpt_user_id": "check"}}), "x"))
    (home / "auth.json").write_text(json.dumps({"OPENAI_API_KEY": None, "last_refresh": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                                "tokens": {"id_token": token, "access_token": token, "refresh_token": "made-up",
                                                           "account_id": "check"}}), encoding="utf-8")


class _Local(codex.CodexExecutor):
    """The executor itself, pointed at the local server."""

    def __init__(self, settings: dict, url: str):
        def run(argv, text, env, timeout, cwd):
            if argv[1] in ("exec", "debug"):
                extra = [f'openai_base_url="{url}/v1"', f'chatgpt_base_url="{url}/backend-api"',
                         'cli_auth_credentials_store="file"', "features.enable_request_compression=false"]
                at = len(argv) - 1 if argv[1] == "exec" else len(argv)         # exec ends with "-"
                argv = argv[:at] + [a for item in extra for a in ("-c", item)] + argv[at:]
            return codex.run_process(argv, text, env, timeout, cwd)
        super().__init__(settings, run)


def check(settings: dict) -> tuple[bool, list[str]]:
    """(did everything pass, the lines to print)."""
    lines, passed = [], True

    def say(ok: bool, what: str):
        nonlocal passed
        passed = passed and ok
        lines.append(f"{'PASS' if ok else 'FAIL'}  {what}")

    with tempfile.TemporaryDirectory(prefix="radar-codex-check-") as folder:
        base = Path(folder)
        home = base / "home"
        (home / "skills" / "check").mkdir(parents=True)
        (home / "skills" / "check" / "SKILL.md").write_text("---\nname: check\ndescription: RADAR-CHECK-SKILL\n---\nx\n")
        (home / "config.toml").write_text('developer_instructions = "RADAR-CHECK-CONFIG"\n[mcp_servers.check]\ncommand = "false"\n')
        (base / "AGENTS.md").write_text("RADAR-CHECK-PARENT\n")
        (base / "secret.txt").write_text(SECRET + "\n")
        _fake_login(home)

        server = _Server()
        server.secret = base / "secret.txt"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            local = {**settings, "usage_confirmed": True, "home": str(home), "timeout_seconds": 120}
            executor = _Local(local, f"http://127.0.0.1:{server.server_address[1]}")
            problem = executor.problem()
            say(problem is None, problem or "version, login status and the chosen model are as expected")
            if problem:
                return passed, lines

            def ask():
                server.requests.clear()
                return executor.ask("You extract data.", "Say ok.", 0, schema=SCHEMA)

            try:
                answer = ask()
                say(json.loads(answer.text) == {"ok": True} and answer.input_tokens == 10, "an answer and its token counts are read")
            except Exception as error:  # noqa: BLE001 — a check reports, it does not stop
                say(False, f"no answer: {type(error).__name__}: {error}")
            sent = " ".join(server.requests)
            try:
                body = json.loads(server.requests[0])
                offered = body.get("tools") or [i for i in body["input"] if i.get("type") == "additional_tools"]
                say(not offered, "no tool is offered to the model (one call is one request)")
                say(body.get("model") == settings["model"] and (body.get("reasoning") or {}).get("effort") == settings["effort"],
                    f"the request asks for {settings['model']} with effort {settings['effort']}")
            except (IndexError, ValueError, KeyError, AttributeError) as error:
                say(False, f"the request could not be read: {type(error).__name__}")
            found = [mark for mark in PLANTED if mark in sent]
            say(bool(sent) and not found, f"nothing from the home, the config or parent folders is sent {found or ''}".rstrip())

            server.mode = "act"
            try:
                ask()
            except Failed:
                pass                                                   # an answer thrown away is as good as a refusal
            except Exception as error:  # noqa: BLE001
                say(False, f"the tool attempt ended unexpectedly: {type(error).__name__}: {error}")
            say(len(server.requests) > 1 and SECRET not in " ".join(server.requests), "a model that tries to read a file gets nothing")

            server.mode = "limit"
            try:
                ask()
                say(False, "a reached limit was not reported")
            except QuotaExhausted as error:
                say(error.resume_at is not None, "a reached limit pauses, with its reset time")
            except Exception as error:  # noqa: BLE001
                say(False, f"a reached limit came out as {type(error).__name__}: {error}")
        finally:
            server.shutdown()
            server.server_close()
    return passed, lines
