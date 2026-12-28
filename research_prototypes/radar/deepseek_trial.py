"""One paid DeepSeek call over a few real articles, measured. Experimental: nothing in the system imports it.

    uv run python -m research_prototypes.radar.deepseek_trial             free: what would be sent, its worst case, the balance
    uv run python -m research_prototypes.radar.deepseek_trial --pay       the same, then ONE model call
    uv run python -m research_prototypes.radar.deepseek_trial --replay DIR    free: read the kept answer of an earlier trial again

    --ids 11,12,13,14,15   these articles (default: the newest five with text that were never analysed)
    --db FILE              read the articles from this database instead of the system's
    --out DIR              where the throwaway copy goes (default: a new folder under the system's temporary folder)
    --max-tokens N         room for thinking and answer together (default: ai.max_tokens in settings.yaml, or what fits the ceiling)
    --no-thinking          turn DeepSeek's thinking mode off (it is on by default); the whole limit is then for the answer
    --ledger FILE          where the trials' own spend is kept (default: ~/radar-trials/spend.jsonl)

The database is opened read-only. The chosen articles, my tags and my name decisions are copied into a new database in the
output folder, and today's prompt, checks and event rules run on that copy. No fallback, no automatic resend and no "same
event?" question: after the one call every further question is refused.

One slip of the model is repaired here and nowhere else: `role: "context"`, a word of the neighbouring field `affects`. Such a
subject is read as only named (`affects: "context"`), so it never gives a signal. Any other break of the schema still costs the
article. The kept raw answer is never changed.

Money: one call may cost at most $0.30 in the worst case, and nothing raises that; a call that could cost more is not made. The
system's database does not learn of the spend, so the trials keep their own record, a file that is only added to. The worst case
is written before the call and the real cost after it; a call whose cost was never learnt stays at its worst case. The monthly AI
limit is checked against the system's spend and this record together.

What is measured: seconds, tokens (cached, thinking), the balance DeepSeek reports before and after, and the cost those tokens
have at the list price. The balance can be coarser than the cost of one call, so both are shown."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import openai

from shared import ai, clock, config, redact
from shared import db as dbmod
from shared.radar import budget, calls, enrich, events, extract, impacts, replay, report, view
from shared.radar import executor as executors
from shared.radar.entities import Resolver

BASE = "https://api.deepseek.com"
ARTICLES = 5
MAX_USD = 0.30                      # the most one call may cost, at the peak prices of settings.yaml. No option changes it
LEAST_TOKENS = 16_000               # less room than the system itself gives would only pay for a cut answer
LEDGER = Path("~/radar-trials/spend.jsonl")
CACHED_PER_MILLION = 0.006          # dollars, peak, deepseek-flash (DeepSeek's pricing page, 2026-12); off-peak is half
WAIT_SECONDS, EVERY_SECONDS = 180, 15       # how long a late booking of the balance is waited for
COLUMNS = "id, title, full_text, published_at, created_at, tags, text_missing, companies"


class Refused(Exception):
    """Nothing was paid; the message says why."""


# --- DeepSeek --------------------------------------------------------------------------------------------------------------

def balance(key: str, opener=urllib.request.urlopen) -> dict[str, Decimal]:
    """currency → total balance, as DeepSeek reports it now. Free."""
    request = urllib.request.Request(f"{BASE}/user/balance", headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
    try:
        with opener(request, timeout=30) as answer:
            data = json.loads(answer.read())
        return {item["currency"]: Decimal(str(item["total_balance"])) for item in data["balance_infos"]}
    except urllib.error.HTTPError as error:
        raise Refused(f"the balance could not be read: HTTP {error.code}") from None
    except (OSError, KeyError, TypeError, ValueError, ArithmeticError) as error:
        raise Refused(f"the balance could not be read: {type(error).__name__}") from None


def system_prompt() -> str:
    """Today's prompt plus today's schema. The system's own API executor does not send the schema (the Codex one does), and an
    answer with one missing key is thrown away."""
    return f"{extract.SYSTEM}\n\nThe JSON schema of the answer:\n{json.dumps(extract.SCHEMA, ensure_ascii=False)}"


class OneCall(executors.ApiExecutor):
    """Sends one request in its life. The raw answer is on disk before anything reads it."""

    def __init__(self, client, entry: dict, out: Path, thinking: bool = True):
        self.client, self.entry, self.out, self.thinking = client, entry, out, thinking
        self.sent = False
        self.seconds: float | None = None
        self.usage: dict = {}
        self.finish = self.served = None
        self.repaired = 0

    def model(self, conn) -> str:
        return f"{self.entry['provider']}:{self.entry['model']}"

    def worst_case(self, system: str, payload: str, max_tokens: int, conn) -> float:
        return budget.worst_case(executors.JOB, system_prompt(), payload, max_tokens, conn)

    def ask(self, system: str, payload: str, max_tokens: int, *, schema: dict, run, conn) -> executors.Answer:
        if self.sent:
            raise executors.NotSent("this trial makes one call only")
        self.sent = True
        began = time.monotonic()
        # api-docs.deepseek.com/guides/thinking_mode: on unless the request says this
        more = {} if self.thinking else {"extra_body": {"thinking": {"type": "disabled"}}}
        try:
            got = self.client.chat.completions.create(
                model=self.entry["model"], max_tokens=max_tokens,
                messages=[{"role": "system", "content": system_prompt()}, {"role": "user", "content": payload}], **more)
        except openai.APIStatusError as error:
            raise executors.Failed(f"HTTP {error.status_code}") from error
        except openai.APIConnectionError as error:
            raise executors.Failed("no answer (connection or time limit); it may still be billed") from error
        finally:
            self.seconds = time.monotonic() - began
        raw = got.model_dump(mode="json")
        (self.out / "answer.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
        return self.read(raw, conn)

    def read(self, raw: dict, conn) -> executors.Answer:
        self.usage = tokens(raw.get("usage") or {})
        choice = (raw.get("choices") or [{}])[0]
        self.finish, self.served = choice.get("finish_reason"), raw.get("model")
        if self.finish == "length":
            raise executors.Failed("the answer was cut at the token limit", cut=True)
        used = self.usage
        text, self.repaired = repair((choice.get("message") or {}).get("content") or "")
        return executors.Answer(text, self.model(conn), used["input"], used["cached"], used["output"], used["thinking"])


class Kept(OneCall):
    """The answer an earlier trial kept, given again: no client, no network, no cost."""

    def __init__(self, raw: dict, entry: dict, out: Path):
        super().__init__(None, entry, out)
        self.raw = raw

    def worst_case(self, system: str, payload: str, max_tokens: int, conn) -> float:
        return 0.0

    def ask(self, system: str, payload: str, max_tokens: int, *, schema: dict, run, conn) -> executors.Answer:
        if self.sent:
            raise executors.NotSent("a replay reads one answer only")
        self.sent = True
        return self.read(self.raw, conn)


def repair(answer: str) -> tuple[str, int]:
    """(the answer, how many subjects were repaired). A subject whose `role` is "context" becomes one that is only named: the
    role is then harmless, because `affects: "context"` keeps it out of every signal. Untouched when there is none."""
    try:
        data, count = ai.parse_json(answer), 0
        for entry in data["articles"]:
            for claim in entry["claims"]:
                for subject in claim["subjects"]:
                    if subject["role"] == "context" and subject["affects"] in extract.AFFECTS:
                        subject.update(role="subject", affects="context")
                        count += 1
    except (ValueError, KeyError, TypeError):           # broken in another way: the schema check says so
        return answer, 0
    return (json.dumps(data, ensure_ascii=False), count) if count else (answer, 0)


def tokens(usage: dict) -> dict:
    """input (all of it), cached (part of the input), output (all of it), thinking (part of the output); None = not reported."""
    cached = usage.get("prompt_cache_hit_tokens")
    if cached is None:
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    return {"input": usage.get("prompt_tokens"), "cached": cached, "output": usage.get("completion_tokens"),
            "thinking": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")}


def list_price(used: dict, model: str) -> float | None:
    """Dollars at the peak list price; off-peak is half."""
    if used.get("input") is None or used.get("output") is None:
        return None
    per_in, per_out, _ = ai.price_of(model)
    cached = used.get("cached") or 0
    return ((used["input"] - cached) * per_in + cached * CACHED_PER_MILLION + used["output"] * per_out) / 1_000_000


# --- the trials' own money -------------------------------------------------------------------------------------------------

def room(payload: str, wanted: int | None) -> tuple[int, float]:
    """(answer limit in tokens, worst case in dollars) of the call. Never above MAX_USD."""
    cost = lambda n: budget.worst_case(executors.JOB, system_prompt(), payload, n, None)       # noqa: E731
    _, per_out, _ = ai.price_of(ai.chain(executors.JOB)[0]["model"])
    fits = int((MAX_USD - cost(0)) / per_out * 1_000_000) - 1
    limit = min(int(config.settings()["ai"]["max_tokens"]), fits) if wanted is None else wanted
    if limit < 1 or limit > fits or (wanted is None and limit < LEAST_TOKENS):
        raise Refused(f"the call could cost more than ${MAX_USD:.2f}: these articles leave room for {max(fits, 0):,} answer tokens "
                      f"({limit if wanted else LEAST_TOKENS:,} wanted). Choose shorter articles or fewer (--ids)")
    return limit, cost(limit)


class Ledger:
    """What the trials spent: one JSON object a line, only ever added to. Kinds: `reserved` (the worst case, before the call),
    `settled` (the cost of its tokens at the peak price), `balance` (what DeepSeek's balance showed)."""

    def __init__(self, path: Path):
        self.path = path.expanduser().resolve()
        outside(self.path)

    def spent(self, month: str = "") -> float:
        """Dollars of every trial, or of those of `month` (YYYY-MM). A trial that was never settled counts as its worst case."""
        found: dict = {}
        try:
            text = self.path.read_text(encoding="utf-8") if self.path.exists() else ""
            for row in map(json.loads, text.splitlines()):
                if row["kind"] in ("reserved", "settled"):
                    at, _ = found.get(row["trial"], (row["at"], 0))
                    found[row["trial"]] = (at, float(row["usd"]))
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise Refused(f"the spend record {self.path} cannot be read ({type(error).__name__}); look at it before paying") from None
        return sum(usd for at, usd in found.values() if at.startswith(month))

    def add(self, trial_id: str, kind: str, usd: float | None, **more) -> None:
        line = json.dumps({"at": clock.utc_iso(), "trial": trial_id, "kind": kind, "usd": usd, **more}, default=str, ensure_ascii=False)
        with open(self.path, "a", encoding="utf-8") as file:
            file.write(line + "\n")
            file.flush()
            os.fsync(file.fileno())

    @contextmanager
    def alone(self):
        """One paid trial at a time: two would pass the monthly limit together and mix their balances."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle = open(self.path, "a", encoding="utf-8")
        except OSError as error:
            raise Refused(f"the spend record {self.path} cannot be written ({type(error).__name__})") from None
        with handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise Refused("another trial is running (or the spend record cannot be locked)") from None
            yield


def outside(path: Path) -> None:
    config._refuse_drive(path)
    if path == config.ROOT or config.ROOT in path.parents:
        raise Refused(f"choose a place outside the repository, not {path}")


# --- the throwaway copy ----------------------------------------------------------------------------------------------------

def open_readonly(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise Refused(f"there is no database at {path}")
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
    conn.execute("PRAGMA query_only = ON")
    return conn


def choose(source, ids: list[int] | None, max_chars: int) -> list[dict]:
    """The articles, prepared as the system prepares them."""
    if ids is None:
        rows = source.execute(f"SELECT {COLUMNS} FROM articles WHERE text_missing = 0 AND trim(coalesce(full_text, '')) != '' "
                              "AND id NOT IN (SELECT article_id FROM radar_enrichments) ORDER BY created_at DESC, id DESC LIMIT ?",
                              (ARTICLES,)).fetchall()
    else:
        rows = [source.execute(f"SELECT {COLUMNS} FROM articles WHERE id = ?", (i,)).fetchone() for i in ids]
        if missing := [i for i, row in zip(ids, rows) if row is None]:
            raise Refused(f"no such article: {missing}")
    items = [{**enrich.prepare(row, max_chars), "again": False} for row in rows]
    if bad := [item["id"] for item in items if item["missing"]]:
        raise Refused(f"no text is stored for article {bad}")
    if not items:
        raise Refused("no article with text was found")
    return items


def throwaway(source, path: Path, ids: list[int]) -> sqlite3.Connection:
    target = sqlite3.connect(path)
    dbmod.upgrade(target)
    replay._copy(source, target, "tags")
    replay._copy(source, target, "articles", f"id IN ({', '.join('?' * len(ids))})", tuple(ids))
    if source.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'radar_mappings'").fetchone():
        replay._copy(source, target, "radar_mappings")
    target.commit()
    return target


def analyse(target, items: list[dict], settings: dict, one: OneCall, ceiling: float, seclist=None) -> str:
    """Today's extraction and event rules on the copy. Returns what stopped it, or ""."""
    run, stats = SimpleNamespace(id=None), enrich.Stats()
    asker = calls.Asker(one, ceiling, settings["quota_wait_hours"], max_calls=1)
    enrich._extract(target, run, asker, Resolver(target, seclist), items, settings, None, stats)
    events.assign(target, run, asker, settings, None, {item["id"] for item in items})
    return stats.note


# --- what else used the same account ----------------------------------------------------------------------------------------

def others(system_db: Path, since: str) -> tuple[int, float] | None:
    """(calls, dollars) the system itself booked with DeepSeek since then; None when its database is not here."""
    if not system_db.exists():
        return None
    conn = open_readonly(system_db)
    try:
        return conn.execute("SELECT count(*), coalesce(sum(cost_usd), 0) FROM ai_calls WHERE provider = 'deepseek' "
                            "AND created_at >= ?", (since,)).fetchone()
    finally:
        conn.close()


def running(system_db: Path) -> list[str]:
    if not system_db.exists():
        return []
    conn = open_readonly(system_db)
    try:
        since = clock.utc_iso(clock.now_utc() - timedelta(hours=3))
        return [r[0] for r in conn.execute("SELECT DISTINCT job FROM runs WHERE status = 'running' AND started_at >= ?", (since,))]
    finally:
        conn.close()


def month_room(system_db: Path) -> float:
    """What is left of the program's monthly AI limit."""
    limit = float((config.settings().get("budget") or {}).get("ai_monthly_max_usd") or 0)
    if not system_db.exists():
        return limit
    conn = open_readonly(system_db)
    try:
        return limit - ai.month_spend(conn)
    finally:
        conn.close()


# --- the report -------------------------------------------------------------------------------------------------------------

def money(amounts: dict[str, Decimal]) -> str:
    return " + ".join(f"{value} {name}" for name, value in amounts.items()) or "none"


def spent(before: dict, after: dict) -> dict[str, Decimal]:
    return {name: before[name] - after[name] for name in before if name in after}


def step(amounts: dict[str, Decimal]) -> str:
    """The smallest change the reported balance can show."""
    return " / ".join(f"{Decimal(1).scaleb(value.as_tuple().exponent)} {name}" for name, value in amounts.items())


def settled(key: str, before: dict, read=balance, sleep=time.sleep) -> tuple[dict, int]:
    """(the balance once it moved and then stood still, or the last one read; the seconds waited)."""
    last, waited = read(key), 0
    while waited < WAIT_SECONDS:
        sleep(EVERY_SECONDS)
        waited += EVERY_SECONDS
        try:
            now = read(key)
        except Refused:
            continue
        if now == last and now != before:
            break
        last = now
    return last, waited


def repair_line(one: OneCall) -> list[str]:
    return [f'Repaired: {one.repaired} subject(s) with role "context", read as only named'] if one.repaired else []


def quality(target) -> list[str]:
    states = dict(target.execute("SELECT status, count(*) FROM radar_enrichments GROUP BY status").fetchall())
    claims = report.claims(target)
    verdicts = [c["verdict"] for c in claims]
    counted = sum(1 for claim in claims for row in impacts.impacts([claim])
                  if row["status"] == "confirmed" and row["basis"] in impacts.COUNTED)
    reasons = [r[0] for r in target.execute("SELECT DISTINCT reason FROM radar_enrichments WHERE reason IS NOT NULL")]
    return [f"Articles answered: {states.get('ok', 0)} · unusable: {states.get('failed', 0) + states.get('interrupted', 0)}"
            + (f" ({', '.join(reasons)})" if reasons else ""),
            f"Claims: {len(claims)} · accepted {verdicts.count('accepted')}, flagged {verdicts.count('flagged')}, "
            f"rejected {verdicts.count('rejected')} · counted signals: {counted}"]


def money_lines(cost: float | None, most: float, ledger: Ledger) -> list[str]:
    lines = [f"Booked in {ledger.path}: ${cost if cost is not None else most:.5f}"
             + (" (peak price)" if cost is not None else " (the worst case: the real cost was not learnt)")
             + f". All trials so far: ${ledger.spent():.5f}."]
    if cost is not None and cost > MAX_USD:
        lines.append(f"WARNING: the call cost more than the ${MAX_USD:.2f} ceiling. DeepSeek did not keep to the answer limit: "
                     "make no further call before this is understood.")
    return lines


def measured(one: OneCall, count: int, before: dict, after: dict, waited: int, other: tuple | None) -> list[str]:
    used = one.usage
    show = lambda name: "not reported" if used.get(name) is None else f"{used[name]:,}"       # noqa: E731
    lines = [f"Model: asked {one.entry['model']}, answered by {one.served or '-'} · finish: {one.finish or '-'}",
             f"Time of the call: {one.seconds or 0:.1f} s",
             f"Input tokens: {show('input')} (from cache: {show('cached')})",
             f"Output tokens: {show('output')} (thinking: {show('thinking')})"]
    if not one.thinking and used.get("thinking"):
        lines.append("WARNING: thinking was turned off, but DeepSeek reports thinking tokens: this is not a run without thinking.")
    if used.get("input") is not None and used.get("output") is not None:
        total = used["input"] + used["output"]
        lines.append(f"Total: {total:,} tokens, {total / count:,.0f} an article")
        limit = view.cfg()["enrich"]["max_tokens"]
        if used["output"] > limit:
            lines.append(f"NOTE: this answer would be cut under today's radar.enrich.max_tokens ({limit:,})")
    cost = list_price(used, one.entry["model"])
    if cost is not None:
        lines.append(f"Cost by tokens at the list price: ${cost:.5f} peak, ${cost / 2:.5f} off-peak "
                     f"(100 articles: ${cost / count * 100:.3f} / ${cost / count * 50:.3f})")
    difference = spent(before, after)
    lines += [f"Balance before: {money(before)}", f"Balance after:  {money(after)} (read {waited} s after the call)",
              f"REAL SPEND by balance: {money(difference)} (the balance moves in steps of {step(before)})"]
    if not after:
        lines[-2:] = ["Balance after:  could not be read. Run again without --pay to read it; the first figure is in result.json."]
    elif not any(difference.values()):
        lines.append("The balance has not moved: the call cost less than one step, or it is not booked yet. Run again without "
                     "--pay later to read it; the first figure is in result.json.")
    if other is None:
        lines.append("Other DeepSeek use meanwhile: unknown (the system's database is not on this machine).")
    elif other[0]:
        lines.append(f"WARNING: the system made {other[0]} other DeepSeek call(s) meanwhile (about ${other[1]:.5f}): the balance "
                     "difference holds them too.")
    else:
        lines.append("Other DeepSeek calls of the system meanwhile: none. Hermes chat is not seen from here.")
    return lines


def arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="One measured DeepSeek call over a few real articles.")
    parser.add_argument("--pay", action="store_true", help="make the one paid call")
    parser.add_argument("--ids", type=lambda text: [int(n) for n in text.replace(",", " ").split()])
    parser.add_argument("--db", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--max-tokens", type=int)
    parser.add_argument("--no-thinking", action="store_true", help="turn DeepSeek's thinking mode off")
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--replay", type=Path, metavar="DIR", help="read the kept answer of an earlier trial again (free)")
    args = parser.parse_args(argv)
    if args.replay and (args.pay or args.ids or args.db or args.max_tokens or args.no_thinking):
        parser.error("--replay takes no other option than --out")
    if args.ids is not None and (len(set(args.ids)) != len(args.ids) or not 1 <= len(args.ids) <= ARTICLES):
        parser.error(f"--ids takes 1 to {ARTICLES} different article numbers")
    return args


def again(args, seclist=None) -> int:
    """Read a kept answer once more, over the articles, tags and name decisions its own trial copied."""
    folder = args.replay.expanduser().resolve()
    try:
        kept = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        raw = json.loads((folder / "answer.json").read_text(encoding="utf-8"))
        ids, model = [int(n) for n in kept["articles"]], str(kept["model"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Refused(f"{folder} holds no trial that can be read again ({type(error).__name__})") from None
    source = open_readonly(folder / "trial.sqlite")
    try:
        settings = dict(view.cfg()["enrich"])
        items = choose(source, ids, settings["max_input_chars"])
        settings.update(batch_size=len(items), per_run_max=len(items), per_day_max=len(items), batch_max_chars=sys.maxsize)
        out = prepared(args.out)
        target = throwaway(source, out / "trial.sqlite", ids)
    finally:
        source.close()
    one = Kept(raw, {"provider": "deepseek", "model": model}, out)
    problem = analyse(target, items, settings, one, MAX_USD, seclist)
    if one.finish == "length":
        problem = "the kept answer was cut at the token limit, so nothing of it could be used"
    lines = [f"Read again from {folder}. No model was asked and nothing was paid.", *repair_line(one), *quality(target)]
    claims = [line for item in items for line in report.article(target, item["id"])]
    (out / "claims.txt").write_text("\n".join(claims) + "\n", encoding="utf-8")
    target.close()
    print("\n".join([*lines, *([f"Problem: {problem}"] if problem else []), f"Files: {out} (claims.txt, trial.sqlite)."]))
    return 1 if problem else 0


def prepared(wanted: Path | None) -> Path:
    """The output folder: outside the repository, and never one that already holds a trial."""
    out = (wanted or Path(tempfile.mkdtemp(prefix="radar-deepseek-"))).expanduser().resolve()
    outside(out)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "trial.sqlite").exists():
        raise Refused(f"{out} already holds a trial")
    return out


def trial(args, make_client=openai.OpenAI, read=balance, sleep=time.sleep, seclist=None) -> int:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        raise Refused("DEEPSEEK_API_KEY is not set")
    entry = ai.chain(executors.JOB)[0]
    if entry["provider"] != "deepseek":
        raise Refused(f"the first model of the '{executors.JOB}' job is {entry['provider']}'s, not DeepSeek's")
    system_db, ledger = config.db_path(), Ledger(args.ledger)
    settings = dict(view.cfg()["enrich"])
    source = open_readonly((args.db or system_db).expanduser())
    try:
        try:
            items = choose(source, args.ids, settings["max_input_chars"])
        except sqlite3.Error as error:
            raise Refused(f"the articles could not be read: {error}") from None
        payload = extract.payload([item["post"] for item in items])
        limit, most = room(payload, args.max_tokens)
        # one batch whatever the articles' length: a second batch would be left out by the one-call limit
        settings.update(batch_size=len(items), per_run_max=len(items), per_day_max=len(items), batch_max_chars=sys.maxsize,
                        max_tokens=limit)
        print(f"Model: {entry['model']} · one call · {len(items)} article(s) in one batch · {len(payload):,} characters of articles")
        for item in items:
            print(f"  {item['id']} · {item['day'] or '-'} · {len(item['source']):,} characters · {(item['title'] or '')[:70]}")
        print(f"Thinking: {'off' if args.no_thinking else 'on (the default)'} · answer limit {limit:,} tokens")
        print(f"Worst case: ${most:.3f}, ceiling ${MAX_USD:.2f} (peak price, the whole answer limit of {limit:,} tokens used)")
        print(f"Earlier trials: ${ledger.spent():.5f} in all ({ledger.path})")
        if busy := running(system_db):
            print(f"WARNING: running now: {', '.join(busy)}. If they use DeepSeek, the balance difference holds their calls too.")
        before = read(key)
        print(f"Balance now: {money(before)}")
        if not args.pay:
            print("Nothing was asked and nothing was paid. Add --pay to make the one call.")
            return 0
        with ledger.alone():
            if most > month_room(system_db) - ledger.spent(clock.utc_iso()[:7]):
                raise Refused("the program's monthly AI limit has no room for the worst case")
            out = prepared(args.out)
            target = throwaway(source, out / "trial.sqlite", [item["id"] for item in items])
            client = make_client(api_key=key, base_url=BASE, timeout=float(config.settings()["ai"]["timeout_s"]), max_retries=0)
            return _paid(OneCall(client, entry, out, not args.no_thinking), target, items, settings, most, ledger, key, before, read, sleep, seclist)
    finally:
        source.close()


def _late(problem: str, work) -> str:
    """Do something with the spend record after the call. A failure is a problem to show, never an end: the money is spent."""
    try:
        work()
    except (OSError, Refused) as error:
        return f"{problem} · spend record: {error}".strip(" ·")
    return problem


def _paid(one: OneCall, target, items, settings, most, ledger, key, before, read, sleep, seclist) -> int:
    trial_id, model, out, problem = uuid.uuid4().hex[:12], one.entry["model"], one.out, ""
    try:
        ledger.add(trial_id, "reserved", most, model=model, articles=[item["id"] for item in items])
    except OSError as error:
        raise Refused(f"the spend record could not be written ({type(error).__name__})") from None
    since = clock.utc_iso()
    print("Asking now; this can take several minutes. Do not stop it: a stopped call can still be billed.", flush=True)
    try:
        problem = analyse(target, items, settings, one, MAX_USD, seclist)          # the ceiling is checked once more in there
    except Exception as error:  # noqa: BLE001: the money is spent, so what it cost is reported whatever happened after
        target.rollback()
        problem = f"{type(error).__name__}: {redact.clean(str(error))}"
    cost = list_price(one.usage, model) if one.sent else 0.0
    if cost is not None:                     # at once: the wait for the balance can be stopped by hand
        problem = _late(problem, lambda: ledger.add(trial_id, "settled", cost, tokens=one.usage))
    answered = target.execute("SELECT count(DISTINCT article_id) FROM radar_enrichments WHERE status = 'ok'").fetchone()[0]
    if not problem and one.finish == "length":
        problem = "the answer was cut at the token limit, so nothing of it could be used"
    elif not problem and answered < len(items):
        problem = f"only {answered} of {len(items)} article(s) got a usable answer; the raw answer is in answer.json"
    try:
        after, waited = settled(key, before, read, sleep)
    except Refused as error:
        after, waited = {}, 0
        problem = f"{problem} · {error}".strip(" ·")
    problem = _late(problem, lambda: ledger.add(trial_id, "balance", None, before=before, after=after))
    lines = measured(one, len(items), before, after, waited, others(config.db_path(), since))
    problem = _late(problem, lambda: lines.extend(money_lines(cost, most, ledger)))
    lines += repair_line(one) + quality(target)
    if problem:
        lines.append(f"Problem: {problem}")
    claims = [line for item in items for line in report.article(target, item["id"])]
    (out / "claims.txt").write_text("\n".join(claims) + "\n", encoding="utf-8")
    (out / "result.json").write_text(json.dumps({
        "trial": trial_id, "asked_at": since, "articles": [item["id"] for item in items], "model": model, "served": one.served,
        "thinking": one.thinking, "repaired": one.repaired, "finish": one.finish, "seconds": one.seconds, "tokens": one.usage, "worst_case_usd": most, "list_price_peak_usd": cost,
        "balance_before": before, "balance_after": after, "problem": problem}, default=str, ensure_ascii=False, indent=1),
        encoding="utf-8")
    target.close()
    print("\n".join(["", *lines, f"Files: {out} (result.json, claims.txt, answer.json, trial.sqlite). Delete the folder when done."]))
    return 1 if problem else 0


def main(argv: list[str] | None = None) -> int:
    try:
        args = arguments(argv)
        return again(args) if args.replay else trial(args)
    except (Refused, ai.AIError, budget.CostUnknown, config.UnsafePath) as error:
        print(f"Stopped, nothing was paid: {redact.clean(str(error))}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
