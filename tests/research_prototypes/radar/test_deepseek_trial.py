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
    code = trial.trial(trial.arguments(["--out", str(out), "--ledger", str(tmp_path / "spend.jsonl"), *argv]), client, balance, lambda s: None, SecList(lambda: []))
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


# --- the trials' own money -------------------------------------------------------------------------------------------------

def rows(tmp_path):
    return [json.loads(line) for line in (tmp_path / "spend.jsonl").read_text(encoding="utf-8").splitlines()]


def test_the_spend_is_kept_beside_the_system_and_not_in_it(ready, tmp_path, capsys):
    before = fingerprint()
    go(tmp_path, Client(ANSWERS), Balance("5.00", "4.98"), "--pay")
    assert [r["kind"] for r in rows(tmp_path)] == ["reserved", "settled", "balance"] and len({r["trial"] for r in rows(tmp_path)}) == 1
    reserved, settled, seen = rows(tmp_path)
    assert settled["usd"] == pytest.approx(0.016806) and settled["usd"] < reserved["usd"] <= trial.MAX_USD
    assert (seen["before"], seen["after"]) == ({"USD": "5.00"}, {"USD": "4.98"})
    assert trial.Ledger(tmp_path / "spend.jsonl").spent() == pytest.approx(0.016806)
    assert fingerprint() == before and "All trials so far: $0.01681." in capsys.readouterr().out


def test_the_worst_case_is_on_disk_before_the_call_and_stays_when_the_cost_is_not_learnt(ready, tmp_path, capsys):
    client, seen = Client(ANSWERS, error=openai.APITimeoutError(request=None)), []
    asked = client.create

    def create(**request):
        seen.extend(rows(tmp_path))
        return asked(**request)
    client.chat.completions.create = create
    go(tmp_path, client, Balance("5.00"), "--pay")
    assert [r["kind"] for r in seen] == ["reserved"] and [r["kind"] for r in rows(tmp_path)] == ["reserved", "balance"]
    assert trial.Ledger(tmp_path / "spend.jsonl").spent() == seen[0]["usd"]
    assert "the real cost was not learnt" in capsys.readouterr().out


def test_the_free_look_writes_no_record(ready, tmp_path):
    go(tmp_path, Client(ANSWERS), Balance("5.00"))
    assert not (tmp_path / "spend.jsonl").exists()


def test_the_ceiling_is_thirty_cents():
    assert trial.MAX_USD == 0.30


def test_the_answer_limit_shrinks_so_that_no_call_can_pass_the_ceiling(ready, tmp_path, monkeypatch):
    monkeypatch.setattr(trial, "MAX_USD", 0.10)             # five articles of the longest kind stay below the real one
    for n in range(11, 16):
        post(ready, n, f"{n} " + "uzun yazı " * 1500, day=26)
    client = Client({})
    go(tmp_path, client, Balance("5.00"), "--pay")
    [request] = client.requests
    assert trial.LEAST_TOKENS <= request["max_tokens"] < config.settings()["ai"]["max_tokens"]
    said = sum(len(m["content"].encode()) for m in request["messages"]) + trial.budget.OVERHEAD_TOKENS
    assert (said * 0.30 + request["max_tokens"] * 1.20) / 1e6 <= trial.MAX_USD


@pytest.mark.parametrize("argv, long", [(("--max-tokens", "300000"), False), ((), True)])
def test_a_call_that_could_cost_more_is_not_made(ready, tmp_path, monkeypatch, argv, long):
    if long:
        monkeypatch.setattr(trial, "MAX_USD", 0.10)
        for n in range(11, 16):
            post(ready, n, f"{n} " + "şğüöçı" * 5000, day=26)              # two bytes a letter
    client = Client(ANSWERS)
    with pytest.raises(trial.Refused, match=r"could cost more than \$0\.[13]0"):
        go(tmp_path, client, Balance("5.00"), "--pay", *argv)
    assert client.requests == [] and not (tmp_path / "spend.jsonl").exists()


def test_the_monthly_limit_counts_the_earlier_trials_of_this_month_too(ready, tmp_path):
    ledger = trial.Ledger(tmp_path / "spend.jsonl")
    ledger.add("old", "reserved", 0.05)
    ledger.add("old", "settled", 0.02)
    ledger.add("lost", "reserved", 29.95)
    assert ledger.spent() == pytest.approx(29.97) and ledger.spent("2020-01") == 0
    client = Client(ANSWERS)
    with pytest.raises(trial.Refused, match="monthly AI limit"):
        go(tmp_path, client, Balance("5.00"), "--pay")
    assert client.requests == []


def test_an_unreadable_record_or_a_second_trial_stops_the_call(ready, tmp_path):
    client = Client(ANSWERS)
    with trial.Ledger(tmp_path / "spend.jsonl").alone(), pytest.raises(trial.Refused, match="another trial"):
        go(tmp_path, client, Balance("5.00"), "--pay")
    (tmp_path / "spend.jsonl").write_text("not json\n")
    with pytest.raises(trial.Refused, match="cannot be read"):
        go(tmp_path, client, Balance("5.00"), "--pay")
    with pytest.raises(trial.Refused, match="outside the repository"):
        trial.Ledger(config.ROOT / "spend.jsonl")
    assert client.requests == []


def test_a_call_above_the_ceiling_is_said_loudly(tmp_path):
    ledger = trial.Ledger(tmp_path / "spend.jsonl")
    assert any("WARNING" in line for line in trial.money_lines(0.31, 0.29, ledger))
    assert not any("WARNING" in line for line in trial.money_lines(0.29, 0.29, ledger))


def test_a_record_that_breaks_after_the_call_does_not_hide_the_spend(ready, tmp_path, capsys):
    client = Client(ANSWERS)
    asked = client.create

    def create(**request):
        (tmp_path / "spend.jsonl").write_text("not json\n")
        return asked(**request)
    client.chat.completions.create = create
    code, _ = go(tmp_path, client, Balance("5.00", "4.98"), "--pay")
    said = capsys.readouterr().out
    assert code == 1 and "REAL SPEND by balance: 0.02 USD" in said and "spend record:" in said and "nothing was paid" not in said


# --- thinking off ---------------------------------------------------------------------------------------------------------

def test_thinking_is_turned_off_only_when_asked(ready, tmp_path, capsys):
    client = Client(ANSWERS)
    go(tmp_path / "a", client, Balance("5.00"), "--pay")
    assert "extra_body" not in client.requests[0] and "Thinking: on (the default)" in capsys.readouterr().out
    client = Client(ANSWERS)
    code, out = go(tmp_path / "b", client, Balance("5.00"), "--pay", "--no-thinking", "--max-tokens", "16000")
    [request] = client.requests
    assert request["extra_body"] == {"thinking": {"type": "disabled"}} and request["max_tokens"] == 16000
    assert code == 0 and json.loads((out / "result.json").read_text(encoding="utf-8"))["thinking"] is False
    said = capsys.readouterr().out
    assert "Thinking: off · answer limit 16,000 tokens" in said
    assert "WARNING: thinking was turned off, but" in said                 # the stand-in reports 7,000 thinking tokens


def test_no_warning_when_no_thinking_is_reported(ready, tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(USAGE, "completion_tokens_details", {"reasoning_tokens": 0})
    go(tmp_path, Client(ANSWERS), Balance("5.00"), "--pay", "--no-thinking")
    assert "thinking was turned off, but" not in capsys.readouterr().out


def test_the_free_look_says_thinking_is_off_and_asks_nothing(ready, tmp_path, capsys):
    client = Client(ANSWERS)
    go(tmp_path, client, Balance("5.00"), "--no-thinking", "--max-tokens", "16000")
    assert client.requests == [] and "Thinking: off" in capsys.readouterr().out


# --- the one repair, and reading a kept answer again ----------------------------------------------------------------------

def slipped(text, **more):
    """An answer whose second subject has a word of `affects` as its role, as DeepSeek wrote on 2026-12-28."""
    one = claim(text)
    named = {**one["subjects"][0], "role": "context", **more}
    return answer({**one, "subjects": [*one["subjects"], named]})


def test_a_role_called_context_is_read_as_only_named(ready, tmp_path, capsys):
    client = Client({**ANSWERS, STRIKE: slipped(STRIKE, affects="own")})
    code, out = go(tmp_path, client, Balance("5.00"), "--pay")
    said = capsys.readouterr().out
    assert code == 0 and "Articles answered: 5" in said and "Repaired: 1 subject(s)" in said
    assert json.loads((out / "result.json").read_text(encoding="utf-8"))["repaired"] == 1
    assert '\\"role\\": \\"context\\"' in (out / "answer.json").read_text(encoding="utf-8")       # the raw answer stays


def test_the_repair_adds_no_signal():
    wrong = json.dumps({"articles": [slipped(STRIKE, affects="own")]}, ensure_ascii=False)
    text, count = trial.repair(wrong)
    first, second = json.loads(text)["articles"][0]["claims"][0]["subjects"]
    assert count == 1 and first["affects"] == "own" and (second["role"], second["affects"]) == ("subject", "context")
    said = {"id": 1, "verdict": "accepted", "reasons": [], "kind": "driver", "attribution": "fact", "state": "happened",
            "reading": "stated", "effect": "supply_down", "metric": "supply_volume", "change": "down", "version": 4,
            "source_class": "none", "source_name": None, "compared_to": None, "market": None, "product": None, "country": None}
    signals = lambda subject: trial.impacts.impacts([{**said, "subjects": [{**subject, "key": "commodity:copper",      # noqa: E731
                                                                            "name": "copper", "evidence": "quote"}]}])
    assert signals(first) and not signals(second)


@pytest.mark.parametrize("text", [
    "not json", "[]", '{"articles": [{"article": 1}]}',
    json.dumps({"articles": [slipped(STRIKE, affects="somebody")]}),              # `affects` is broken too: not guessed
    json.dumps({"articles": [slipped(STRIKE, role="bystander")]}),                # another word: not guessed
    json.dumps({"articles": [answer(claim(STRIKE))]}),
])
def test_nothing_else_is_repaired(text):
    assert trial.repair(text) == (text, 0)


def test_another_unknown_role_still_costs_the_article(ready, tmp_path, capsys):
    go(tmp_path, Client({**ANSWERS, STRIKE: slipped(STRIKE, role="bystander")}), Balance("5.00"), "--pay")
    assert "Articles answered: 4 · unusable: 1 (bad_schema)" in capsys.readouterr().out


def test_a_kept_answer_is_read_again_without_key_network_or_spend(ready, tmp_path, capsys, monkeypatch):
    with monkeypatch.context() as patch:                                          # as the trial was before the repair
        patch.setattr(trial, "repair", lambda text: (text, 0))
        _, old = go(tmp_path, Client({**ANSWERS, STRIKE: slipped(STRIKE)}), Balance("5.00"), "--pay")
    assert "unusable: 1" in capsys.readouterr().out
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    monkeypatch.setattr(trial, "balance", lambda *a, **k: pytest.fail("the balance was read"))
    monkeypatch.setattr(trial.openai, "OpenAI", lambda *a, **k: pytest.fail("a client was made"))
    kept = {p.name: p.read_bytes() for p in old.iterdir()}
    system, spend = fingerprint(), (tmp_path / "spend.jsonl").read_bytes()
    new = tmp_path / "new"
    code = trial.again(trial.arguments(["--replay", str(old), "--out", str(new)]), SecList(lambda: []))
    said = capsys.readouterr().out
    assert code == 0 and "Articles answered: 5 · unusable: 0" in said and "nothing was paid" in said and "Repaired: 1" in said
    assert (new / "claims.txt").exists() and {p.name: p.read_bytes() for p in old.iterdir()} == kept
    assert fingerprint() == system and (tmp_path / "spend.jsonl").read_bytes() == spend
    with pytest.raises(trial.Refused, match="already holds a trial"):
        trial.again(trial.arguments(["--replay", str(old), "--out", str(old)]))


def test_a_folder_without_a_trial_and_mixed_options_are_refused(tmp_path):
    with pytest.raises(trial.Refused, match="holds no trial"):
        trial.again(trial.arguments(["--replay", str(tmp_path)]))
    with pytest.raises(SystemExit):
        trial.arguments(["--replay", str(tmp_path), "--pay"])
