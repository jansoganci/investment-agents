"""The measured DeepSeek call with a stand-in client: no network, no key, nothing paid."""

import hashlib
import io
import json
import urllib.error
from decimal import Decimal
from types import SimpleNamespace

import openai
import pytest

from agents.eye.tags import SecList
from research_prototypes.radar import deepseek_trial as trial
from shared import ai, config
from shared.radar import extract
from tests.radar.helpers import tag
from tests.radar.test_enrich import OTHER, STRIKE, answer, answered, claim, post

USAGE = {"prompt_tokens": 9000, "completion_tokens": 12000, "prompt_cache_hit_tokens": 1000,
         "completion_tokens_details": {"reasoning_tokens": 7000}}


class Client:
    """What `openai.OpenAI` is to the trial. `finish` or `error` make the one call go wrong."""

    def __init__(self, answers, finish="stop", error=None):
        self.answers, self.finish, self.error = answers, finish, error
        self.requests, self.options = [], None
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def __call__(self, **options):
        self.options = options
        return self

    def create(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        said = json.dumps(answered(request["messages"][1]["content"], self.answers), ensure_ascii=False)
        body = {"model": "deepseek-flash", "usage": USAGE, "choices": [{"finish_reason": self.finish, "message": {"content": said}}]}
        return SimpleNamespace(model_dump=lambda mode: body)


class Balance:
    """The balance, reading by reading; the last value stays."""

    def __init__(self, *values):
        self.values, self.reads = list(values), 0

    def __call__(self, key):
        self.reads += 1
        value = self.values.pop(0) if len(self.values) > 1 else self.values[0]
        return {"USD": Decimal(value)}


@pytest.fixture
def ready(db, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-secret-key")
    tag(db, "Bakır", "commodity", maps_to="copper")
    for n in range(1, 8):
        post(db, n, STRIKE if n == 7 else OTHER if n == 6 else f"Uydurma yazı {n}.", day=10 + n)
    return db


def go(tmp_path, client, balance, *argv):
    out = tmp_path / "out"
    code = trial.trial(trial.arguments(["--out", str(out), *argv]), client, balance, lambda s: None, SecList(lambda: []))
    return code, out


def fingerprint():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in config.data_dir().iterdir() if not p.name.endswith("-shm")}


ANSWERS = {STRIKE: answer(claim(STRIKE)), OTHER: answer(claim(OTHER, anchor=None, country="Zambia"))}


def test_without_pay_nothing_is_asked_and_no_file_is_written(ready, tmp_path, capsys):
    client = Client(ANSWERS)
    code, out = go(tmp_path, client, Balance("5.00"))
    said = capsys.readouterr().out
    assert code == 0 and client.requests == [] and client.options is None and not out.exists()
    assert "Balance now: 5.00 USD" in said and "nothing was paid" in said


def test_one_call_holds_the_five_newest_and_the_system_database_stays_as_it_was(ready, tmp_path, capsys):
    before, client = fingerprint(), Client(ANSWERS)
    code, out = go(tmp_path, client, Balance("5.00", "5.00", "4.98"), "--pay")
    said = capsys.readouterr().out
    assert code == 0 and len(client.requests) == 1 and client.options["max_retries"] == 0
    [request] = client.requests
    assert len(json.loads(request["messages"][1]["content"])["articles"]) == 5
    assert json.dumps(extract.SCHEMA, ensure_ascii=False) in request["messages"][0]["content"]
    assert fingerprint() == before
    assert "REAL SPEND by balance: 0.02 USD (the balance moves in steps of 0.01 USD)" in said
    assert "Input tokens: 9,000 (from cache: 1,000)" in said and "Output tokens: 12,000 (thinking: 7,000)" in said
    assert "Articles answered: 5" in said and "Claims: 2 · accepted 2" in said
    kept = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert kept["articles"] == [7, 6, 5, 4, 3] and kept["balance_before"] == {"USD": "5.00"}
    assert "sk-test" not in said + "".join(p.read_text(errors="ignore") for p in out.iterdir() if p.suffix != ".sqlite")


def test_long_articles_still_go_in_one_batch(ready, tmp_path):
    for n in range(11, 16):
        post(ready, n, f"{n} " + "uzun yazı " * 2900, day=26)
    client = Client({})
    go(tmp_path, client, Balance("5.00"), "--pay")
    assert len(client.requests) == 1 and len(json.loads(client.requests[0]["messages"][1]["content"])["articles"]) == 5


def test_a_same_event_question_is_not_asked(ready, tmp_path):
    """Two articles about copper in one country would need the linking model: here their claims just stay apart."""
    client = Client({STRIKE: answer(claim(STRIKE, anchor=None)), OTHER: answer(claim(OTHER, anchor=None))})
    go(tmp_path, client, Balance("5.00"), "--pay", "--ids", "6,7")
    assert len(client.requests) == 1


@pytest.mark.parametrize("client, words", [
    (Client(ANSWERS, finish="length"), "cut at the token limit"),
    (Client(ANSWERS, error=openai.APITimeoutError(request=None)), "may still be billed"),
])
def test_a_call_that_goes_wrong_is_not_repeated_and_the_balance_is_still_read(ready, tmp_path, capsys, client, words):
    code, _ = go(tmp_path, client, Balance("5.00", "4.97"), "--pay")
    said = capsys.readouterr().out
    assert code == 1 and len(client.requests) == 1 and "0.03 USD" in said
    assert words in said and "Articles answered: 0" in said


def test_an_error_after_the_answer_still_reports_the_spend(ready, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(trial.events, "assign", lambda *a, **k: 1 / 0)
    code, out = go(tmp_path, Client(ANSWERS), Balance("5.00", "4.99"), "--pay")
    said = capsys.readouterr().out
    assert code == 1 and "REAL SPEND by balance: 0.01 USD" in said and "ZeroDivisionError" in said
    assert (out / "answer.json").exists()


def test_a_balance_that_does_not_move_is_not_called_free(ready, tmp_path, capsys):
    go(tmp_path, Client(ANSWERS), Balance("5.00"), "--pay")
    said = capsys.readouterr().out
    assert "The balance has not moved" in said and "$0.01681 peak" in said


def test_other_calls_of_the_system_meanwhile_are_named(ready, tmp_path, capsys):
    client = Client(ANSWERS)
    asked = client.create

    def create(**request):
        ai.log_reply(ready, None, ai.Reply("", "deepseek", "deepseek-v4-flash", 10, 10, 0.004, "cheap"))
        return asked(**request)
    client.chat.completions.create = create
    go(tmp_path, client, Balance("5.00", "4.97"), "--pay")
    assert "WARNING: the system made 1 other DeepSeek call(s)" in capsys.readouterr().out


def test_no_room_in_the_monthly_limit_means_no_call(ready, tmp_path):
    ai.log_reply(ready, None, ai.Reply("", "deepseek", "x", 1, 1, 30.0, "cheap"))
    client = Client(ANSWERS)
    with pytest.raises(trial.Refused, match="monthly AI limit"):
        go(tmp_path, client, Balance("5.00"), "--pay")
    assert client.requests == []


def test_the_balance_is_read_as_deepseek_writes_it_and_an_error_shows_no_key():
    body = {"is_available": True, "balance_infos": [{"currency": "USD", "total_balance": "4.10", "granted_balance": "0.00",
                                                    "topped_up_balance": "4.10"}]}
    seen = []

    def says(request, timeout):
        seen.append(request)
        return io.BytesIO(json.dumps(body).encode())

    def refuses(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "no", {}, None)
    assert trial.balance("sk-secret", says) == {"USD": Decimal("4.10")}
    assert seen[0].full_url == "https://api.deepseek.com/user/balance" and seen[0].get_method() == "GET"
    with pytest.raises(trial.Refused) as error:
        trial.balance("sk-secret", refuses)
    assert "401" in str(error.value) and "sk-secret" not in str(error.value)


def test_the_list_price_counts_cached_input_apart():
    used = trial.tokens(USAGE)
    assert trial.list_price(used, "deepseek-v4-flash") == pytest.approx((8000 * 0.30 + 1000 * 0.006 + 12000 * 1.20) / 1e6)
    assert trial.list_price({"input": None, "output": 5}, "deepseek-v4-flash") is None
