"""The trial command with a stand-in client: no network, no key, nothing paid."""

import hashlib
import json
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import openai
import pytest

from research_prototypes.radar_v5 import request, trial
from shared import config

from .conftest import response_of

USAGE = {"prompt_tokens": 4000, "completion_tokens": 600, "prompt_cache_hit_tokens": 3000}
FILLER = " Uydurma metin." * 25


class Client:
    """What `openai.OpenAI` is to the trial. `spoil` changes one raw answer: (how many were made before, the answer) → the answer."""

    def __init__(self, records, spoil=lambda n, raw: raw):
        self.records, self.spoil, self.sent, self.options = records, spoil, [], None
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def __call__(self, **options):
        self.options = options
        return self

    def create(self, **body):
        asked = [a["article"] for a in json.loads(body["messages"][1]["content"])["articles"]]
        self.sent.append({**body, "asked": asked})
        raw = self.spoil(len(self.sent) - 1, {**response_of({i: self.records[i] for i in asked}), "usage": USAGE})
        if isinstance(raw, Exception):
            raise raw
        return SimpleNamespace(model_dump=lambda mode: raw)


@pytest.fixture
def ready(db, posts, monkeypatch):
    """The five made-up posts in a throwaway database."""
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-secret-key")
    for p in posts.values():
        db.execute("INSERT INTO articles (id, url, site, title, published_at, full_text, created_at) VALUES (?, ?, 'x', ?, ?, ?, ?)",
                   (p["id"], f"https://a.example/{p['id']}", p["title"], p["published_at"], p["text"] + FILLER, f"2030-01-1{p['id']}T00:00:00Z"))
    db.commit()
    return db


@pytest.fixture
def go(ready, tmp_path, capsys):
    """Run one command; (exit code, what it printed)."""
    def _go(command, *argv, client=None, folder="t"):
        more = {"make_client": client, "read": lambda key: {"USD": Decimal("5.00")}} if command == "run" else {}
        ledger = ["--ledger", str(tmp_path / "spend.jsonl")] if command == "run" else []
        code = trial.main([command, str(tmp_path / folder), *ledger, *argv], **more)
        return code, capsys.readouterr().out
    return _go


@pytest.fixture
def labelled(go, labels, developments, tmp_path):
    go("pick", "--ids", "1,2,3,4,5")
    (tmp_path / "t" / "developments.json").write_text(json.dumps(developments), encoding="utf-8")
    (tmp_path / "t" / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
    return tmp_path / "t"


def booked(tmp_path):
    return [json.loads(line) for line in (tmp_path / "spend.jsonl").read_text().splitlines()]


def test_pick_takes_a_mix_and_leaves_the_database_alone(go, tmp_path):
    def state():
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in config.data_dir().iterdir() if not p.name.endswith("-shm")}
    before = state()
    code, said = go("pick", "--count", "3")
    kept = json.loads((tmp_path / "t" / "posts.json").read_text())
    assert code == 0 and len(kept) == 3 and state() == before
    assert len({trial._kind(p["title"], p["text"]) for p in kept}) == 3
    for name in ("labels", "developments"):
        assert json.loads((tmp_path / "t" / f"{name}.json").read_text()) == {str(p["id"]): None for p in kept}
    assert go("pick")[0] == 2                              # a folder is never used twice
    _, said = go("pick", "--skip", str(tmp_path / "t"), folder="next")
    later = {p["id"] for p in json.loads((tmp_path / "next" / "posts.json").read_text())}
    assert len(later) == 2 and not later & {p["id"] for p in kept}


def test_the_folder_must_be_outside_the_repository(ready, capsys):
    assert trial.main(["pick", str(config.ROOT / "deneme")]) == 2
    assert not (config.ROOT / "deneme").exists()


def test_nothing_is_asked_before_every_post_is_labelled(go, labelled, labels, perfect):
    client = Client(perfect)
    (labelled / "labels.json").write_text(json.dumps({**labels, 4: None}))
    code, said = go("run", "--pay", client=client)
    assert code == 2 and "not labelled yet: [4]" in said
    (labelled / "labels.json").write_text(json.dumps({**labels, 4: [{"category": "price", "status": "happened", "evidence": ["yok"]}]}))
    code, said = go("run", "--pay", client=client)
    assert code == 2 and "word for word" in said and client.sent == []


@pytest.mark.parametrize("change, why", [({4: None}, "not written yet: [4]"), ({4: [{"what": "x", "evidence": ["yok"]}]}, "word for word"),
                                         ({4: [{"what": "x"}]}, "needs `what` and `evidence`"), (None, "no developments.json")])
def test_nothing_is_asked_before_the_important_developments_are_written(go, labelled, developments, perfect, change, why):
    path, client = labelled / "developments.json", Client(perfect)
    path.write_text(json.dumps({**developments, **change})) if change else path.unlink()
    code, said = go("run", "--pay", client=client)
    assert code == 2 and why in said and client.sent == []


def test_without_pay_only_the_plan_is_shown(go, labelled, perfect, tmp_path):
    client = Client(perfect)
    code, said = go("run", client=client)
    assert code == 0 and "5 call(s)" in said and "nothing was paid" in said
    assert client.options is None and not (tmp_path / "spend.jsonl").exists() and not (labelled / "one.json").exists()


def test_the_question_that_is_sent(go, labelled, perfect):
    client = Client(perfect)
    code, said = go("run", "--pay", client=client)
    assert code == 0 and [s["asked"] for s in client.sent] == [[1], [2], [3], [4], [5]]         # five a call only when asked for
    assert go("run", "--pay", "--way", "five", client=client)[0] == 0 and client.sent[5]["asked"] == [1, 2, 3, 4, 5]
    assert client.options["base_url"] == request.BASE_URL and client.options["max_retries"] == 0
    for s in client.sent:
        assert s["extra_body"] == {"thinking": {"type": "disabled"}} and "thinking" not in s and s["tools"][0]["function"]["strict"] is True
        assert s["model"] == config.settings()["models"]["extract"][0]["model"] and s["messages"][0]["content"] == request.SYSTEM
    assert "sk-test" not in said + "".join(p.read_text() for p in labelled.iterdir())


def test_the_first_call_alone_then_the_rest_and_no_post_twice(go, labelled, perfect, tmp_path):
    client = Client(perfect)
    assert "Calls left: 4" in go("run", "--pay", "--calls", "1", client=client)[1]
    assert "Calls left: 0" in go("run", "--pay", client=client)[1] and len(client.sent) == 5
    assert "already answered" in go("run", "--pay", client=client)[1] and len(client.sent) == 5
    kinds = [r["kind"] for r in booked(tmp_path)]
    assert kinds == ["reserved", "settled"] * 5


@pytest.mark.parametrize("name", ["labels", "developments"])
def test_what_is_written_beforehand_is_fixed_by_the_first_answer(go, labelled, perfect, name):
    client = Client(perfect)
    go("run", "--pay", "--calls", "1", client=client)
    assert "blind" not in go("report")[1]
    path = labelled / f"{name}.json"
    path.write_text(json.dumps(json.loads(path.read_text()), indent=2))
    code, said = go("run", "--pay", client=client)
    assert code == 2 and "changed after the first answer" in said and len(client.sent) == 1
    assert f"the {name} were changed after the first answer. This is no longer a blind measurement" in go("report")[1]


def test_an_error_stops_the_trial_is_booked_at_its_worst_case_and_can_be_asked_again(go, labelled, perfect, tmp_path):
    refused = openai.BadRequestError("schema refused", response=SimpleNamespace(status_code=400, headers={}, request=None), body=None)
    client = Client(perfect, lambda n, raw: refused if n == 1 else raw)
    code, said = go("run", "--pay", client=client)
    assert code == 1 and "HTTP 400" in said and "schema refused" in said and len(client.sent) == 2
    assert [r["kind"] for r in booked(tmp_path)] == ["reserved", "settled", "reserved"]
    assert go("run", "--pay", client=client)[0] == 0 and [s["asked"] for s in client.sent][1:3] == [[2], [2]]


def test_unusable_answers_stop_it_at_once_when_first_and_after_three_later(go, labelled, perfect):
    cut = response_of({}, finish="length")
    client = Client(perfect, lambda n, raw: raw if n == 1 else {**cut, "usage": USAGE})
    code, said = go("run", "--pay", client=client)
    assert code == 1 and len(client.sent) == 1 and "first answer was not usable" in said
    code, said = go("run", "--pay", client=client)
    assert code == 1 and len(client.sent) == 5 and "3 calls in a row" in said


@pytest.mark.parametrize("name, value", [("FOLDER_USD", 0.02), ("month", 0.001)])
def test_no_call_goes_over_a_limit(go, labelled, perfect, monkeypatch, name, value):
    client = Client(perfect, lambda n, raw: {**raw, "usage": {}})                               # the cost is never learnt
    if name == "month":
        monkeypatch.setattr(trial.guards, "month_room", lambda path: value)
    else:
        monkeypatch.setattr(trial, name, value)
    code, said = go("run", "--pay", client=client)
    assert code == 1 and "STOPPED" in said and len(client.sent) == (0 if name == "month" else 1)


def test_a_call_over_its_own_ceiling_is_refused_before_anything_is_paid(go, labelled, perfect, monkeypatch):
    monkeypatch.setattr(trial.guards, "MAX_USD", 0.03)
    client = Client(perfect)
    code, said = go("run", "--pay", "--way", "five", client=client)
    assert code == 2 and "one call could cost" in said and client.sent == []


def test_the_worst_case_covers_the_whole_question_and_answer(posts):
    body = request.body([posts[1]], "deepseek-v4-flash")
    everything = len(json.dumps(body, ensure_ascii=False).encode())
    price = config.settings()["pricing"]["deepseek-v4-flash"]
    assert trial.worst_case(body) >= (everything * price["input"] + body["max_tokens"] * price["output"]) / 1e6


def test_reported_thinking_stops_the_trial(go, labelled, perfect):
    client = Client(perfect, lambda n, raw: {**raw, "usage": {**USAGE, "completion_tokens_details": {"reasoning_tokens": 50}}})
    code, said = go("run", "--pay", client=client)
    assert code == 1 and "thinking tokens" in said and len(client.sent) == 1


def test_the_report_compares_both_ways_on_the_same_posts(go, labelled, perfect):
    def spoil(n, raw):                                     # one post alone fails; the batch calls a planned stop a done one
        if n == 3:
            return {**raw, "choices": [{**raw["choices"][0], "finish_reason": "length"}]}
        if n == 5:
            data = json.loads(raw["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"])
            data["articles"][1]["records"][1]["status"] = "happened"
            raw["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = json.dumps(data)
        return raw
    client = Client(perfect, spoil)
    go("run", "--pay", client=client)
    go("run", "--pay", "--way", "five", client=client)
    code, said = go("report")
    assert code == 0 and "same 4 posts" in said and "usable answers 4 of 5" in said and "usable answers 5 of 5" in said
    assert "[planned → happened: 1]" in said and "100 posts a day" in said
    assert (labelled / "report.txt").exists() and "status: wrong" in (labelled / "details.txt").read_text()


def test_the_sheet_shows_posts_and_labels_to_a_person(go, labelled, posts):
    assert go("sheet")[0] == 0
    text = (labelled / "sheet.md").read_text()
    assert all(p["title"] in text for p in posts.values()) and "Nothing to record" in text and "facility: Örnek" in text
    assert "target price raised from 35 to 40 dollars" in text


# --- the audit and the gate -----------------------------------------------------------------------------------------------------

def judge(folder, errors=None, by=None):
    """Fill the form: everything right, but for `errors` {(post, record): [..]} and `by` {(post, development): [..]}."""
    path = folder / "audit_one.json"
    verdicts = json.loads(path.read_text())
    for i, v in verdicts.items():
        for r in v["records"]:
            r["errors"] = (errors or {}).get((int(i), r["record"]), [])
        for n, d in enumerate(v["developments"], 1):
            d["recorded_by"] = (by or {}).get((int(i), n), [n])
    path.write_text(json.dumps(verdicts))


def test_from_the_form_to_the_audited_report(go, labelled, perfect):
    perfect[4][0]["companies"] = [{"name": "Yok Çelik", "mention": "Yok Çelik"}]
    assert go("audit")[0] == 2                             # nothing to judge yet
    go("run", "--pay", client=Client(perfect))
    said = go("report")[1]
    assert "not yet (command `audit`)" in said and "Held back by the gate: 1 of 7 records" in said
    assert go("audit")[0] == 0
    sheet = (labelled / "audit_one.md").read_text()
    assert any(line.startswith("- number 2:") and "1,2 milyar" in line for line in sheet.splitlines())
    assert "Yok Çelik" in sheet and "gate" not in sheet and "held" not in sheet                 # the reader is not led
    assert "no rate. post 1, record 1: not judged yet" in go("report")[1]
    judge(labelled, {(4, 1): ["company", "unsupported"]})
    code, said = go("report")
    assert code == 0 and "6/7 85.7%" in said and "6/6 100.0%" in said and "1 of 7 records held back, 1 with a critical error and 0 without" in said
    assert "Automatic score against the labels" in said and "Content       precision" in said   # the older score stays
    kept = json.loads((labelled / "held.json").read_text())
    assert [(h["way"], h["article"], h["record"], h["content"]) for h in kept] == [("one", 4, 1, perfect[4][0])] and "companies" in kept[0]["reasons"][0]
    assert len(request.read(json.loads((labelled / "one.json").read_text())[3]["response"], [4]).records[4]) == 2  # nothing was deleted


def test_making_the_form_again_keeps_what_was_judged_and_adds_new_posts(go, labelled, perfect):
    client = Client(perfect)
    go("run", "--pay", "--calls", "2", client=client)
    go("audit")
    judge(labelled, {(2, 1): ["cause"]})
    go("run", "--pay", client=client)
    go("audit")
    verdicts = json.loads((labelled / "audit_one.json").read_text())
    assert set(verdicts) == {"1", "2", "3", "4", "5"} and verdicts["2"]["records"][0]["errors"] == ["cause"]
    assert verdicts["3"]["records"][0]["errors"] is None


def test_the_folder_of_the_first_trial_can_still_be_reported(go, labelled, perfect):
    """Its answers have no `form` and no `qualifier`, and it has no developments."""
    go("run", "--pay", client=Client(perfect))
    calls = json.loads((labelled / "one.json").read_text())
    for c in calls:
        del c["form"]
        function = c["response"]["choices"][0]["message"]["tool_calls"][0]["function"]
        data = json.loads(function["arguments"])
        for r in data["articles"][0]["records"]:
            for n in r["numbers"]:
                del n["qualifier"]
        function["arguments"] = json.dumps(data)
    (labelled / "one.json").write_text(json.dumps(calls))
    (labelled / "developments.json").unlink()
    about = json.loads((labelled / "trial.json").read_text())
    del about["developments"]
    (labelled / "trial.json").write_text(json.dumps(about))
    code, said = go("report")
    assert code == 0 and "usable answers 5 of 5" in said and "precision 100.0% · recall 100.0%" in said and "blind" not in said
    go("audit")
    judge(labelled)
    said = go("report")[1]
    assert next(line for line in said.splitlines() if line.startswith("coverage")).split()[1:3] == ["-", "-"] and "7/7 100.0%" in said


@pytest.mark.parametrize("status", [200, 400])
def test_the_real_client_library_sends_it_as_deepseek_expects(status, posts, perfect):
    """The whole way over the wire, to a server on this machine."""
    got = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            got.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            answer = {**response_of({1: perfect[1]}), "id": "x", "object": "chat.completion", "created": 1, "model": "m", "usage": USAGE}
            said = json.dumps(answer if status == 200 else {"error": {"message": "schema refused"}}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(said)))
            self.end_headers()
            self.wfile.write(said)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        client = openai.OpenAI(api_key="sk-test", base_url=f"http://127.0.0.1:{server.server_port}/beta", max_retries=0, timeout=10)
        body = request.body([posts[1]], "deepseek-v4-flash")
        if status == 400:
            with pytest.raises(RuntimeError, match="HTTP 400.*schema refused"):
                trial._ask(client, body)
        else:
            raw, _ = trial._ask(client, body)
            assert request.read(raw, [1]).records == {1: perfect[1]}
            assert trial.guards.tokens(raw["usage"]) == {"input": 4000, "cached": 3000, "output": 600, "thinking": None}
    finally:
        server.shutdown()
        server.server_close()
    assert got == [("/beta/chat/completions", body)]
