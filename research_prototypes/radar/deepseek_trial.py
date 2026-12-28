"""One paid DeepSeek call over a few real articles, measured. Experimental: nothing in the system imports it.

    uv run python -m research_prototypes.radar.deepseek_trial             free: what would be sent, its worst case, the balance
    uv run python -m research_prototypes.radar.deepseek_trial --pay       the same, then ONE model call

    --ids 11,12,13,14,15   these articles (default: the newest five with text that were never analysed)
    --db FILE              read the articles from this database instead of the system's
    --out DIR              where the throwaway copy goes (default: a new folder under the system's temporary folder)
    --max-tokens N         room for thinking and answer together (default: ai.max_tokens in settings.yaml)

The database is opened read-only. The chosen articles, my tags and my name decisions are copied into a new database in the
output folder, and today's prompt, checks and event rules run on that copy. No fallback, no automatic resend and no "same
event?" question: after the one call every further question is refused. The spend is not booked in the system's own database.

What is measured: seconds, tokens (cached, thinking), the balance DeepSeek reports before and after, and the cost those tokens
have at the list price. The balance can be coarser than the cost of one call, so both are shown."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.request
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

    def __init__(self, client, entry: dict, out: Path):
        self.client, self.entry, self.out = client, entry, out
        self.sent = False
        self.seconds: float | None = None
        self.usage: dict = {}
        self.finish = self.served = None

    def model(self, conn) -> str:
        return f"{self.entry['provider']}:{self.entry['model']}"

    def worst_case(self, system: str, payload: str, max_tokens: int, conn) -> float:
        return budget.worst_case(executors.JOB, system_prompt(), payload, max_tokens, conn)

    def ask(self, system: str, payload: str, max_tokens: int, *, schema: dict, run, conn) -> executors.Answer:
        if self.sent:
            raise executors.NotSent("this trial makes one call only")
        self.sent = True
        began = time.monotonic()
        try:
            got = self.client.chat.completions.create(
                model=self.entry["model"], max_tokens=max_tokens,
                messages=[{"role": "system", "content": system_prompt()}, {"role": "user", "content": payload}])
        except openai.APIStatusError as error:
            raise executors.Failed(f"HTTP {error.status_code}") from error
        except openai.APIConnectionError as error:
            raise executors.Failed("no answer (connection or time limit); it may still be billed") from error
        finally:
            self.seconds = time.monotonic() - began
        raw = got.model_dump(mode="json")
        (self.out / "answer.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
        self.usage = tokens(raw.get("usage") or {})
        choice = (raw.get("choices") or [{}])[0]
        self.finish, self.served = choice.get("finish_reason"), raw.get("model")
        if self.finish == "length":
            raise executors.Failed("the answer was cut at the token limit", cut=True)
        used = self.usage
        return executors.Answer((choice.get("message") or {}).get("content") or "", self.model(conn), used["input"],
                                used["cached"], used["output"], used["thinking"])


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


def measured(one: OneCall, count: int, before: dict, after: dict, waited: int, other: tuple | None) -> list[str]:
    used = one.usage
    show = lambda name: "not reported" if used.get(name) is None else f"{used[name]:,}"       # noqa: E731
    lines = [f"Model: asked {one.entry['model']}, answered by {one.served or '-'} · finish: {one.finish or '-'}",
             f"Time of the call: {one.seconds or 0:.1f} s",
             f"Input tokens: {show('input')} (from cache: {show('cached')})",
             f"Output tokens: {show('output')} (thinking: {show('thinking')})"]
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
    parser.add_argument("--max-tokens", type=int, default=int(config.settings()["ai"]["max_tokens"]))
    args = parser.parse_args(argv)
    if args.ids is not None and (len(set(args.ids)) != len(args.ids) or not 1 <= len(args.ids) <= ARTICLES):
        parser.error(f"--ids takes 1 to {ARTICLES} different article numbers")
    return args


def trial(args, make_client=openai.OpenAI, read=balance, sleep=time.sleep, seclist=None) -> int:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        raise Refused("DEEPSEEK_API_KEY is not set")
    entry = ai.chain(executors.JOB)[0]
    if entry["provider"] != "deepseek":
        raise Refused(f"the first model of the '{executors.JOB}' job is {entry['provider']}'s, not DeepSeek's")
    system_db = config.db_path()
    settings = dict(view.cfg()["enrich"])
    source = open_readonly((args.db or system_db).expanduser())
    try:
        try:
            items = choose(source, args.ids, settings["max_input_chars"])
        except sqlite3.Error as error:
            raise Refused(f"the articles could not be read: {error}") from None
        # one batch whatever the articles' length: a second batch would be left out by the one-call limit
        settings.update(batch_size=len(items), per_run_max=len(items), per_day_max=len(items), batch_max_chars=sys.maxsize,
                        max_tokens=args.max_tokens)
        payload = extract.payload([item["post"] for item in items])
        most = budget.worst_case(executors.JOB, system_prompt(), payload, args.max_tokens, None)
        print(f"Model: {entry['model']} · one call · {len(items)} article(s) in one batch · {len(payload):,} characters of articles")
        for item in items:
            print(f"  {item['id']} · {item['day'] or '-'} · {len(item['source']):,} characters · {(item['title'] or '')[:70]}")
        print(f"Worst case: ${most:.3f} (peak price, the whole answer limit of {args.max_tokens:,} tokens used)")
        if busy := running(system_db):
            print(f"WARNING: running now: {', '.join(busy)}. If they use DeepSeek, the balance difference holds their calls too.")
        before = read(key)
        print(f"Balance now: {money(before)}")
        if not args.pay:
            print("Nothing was asked and nothing was paid. Add --pay to make the one call.")
            return 0
        if most > month_room(system_db):
            raise Refused("the program's monthly AI limit has no room for the worst case")
        out = (args.out or Path(tempfile.mkdtemp(prefix="radar-deepseek-"))).expanduser().resolve()
        config._refuse_drive(out)
        if out == config.ROOT or config.ROOT in out.parents:
            raise Refused("choose a folder outside the repository: article texts never go into git")
        out.mkdir(parents=True, exist_ok=True)
        if (out / "trial.sqlite").exists():
            raise Refused(f"{out} already holds a trial")
        target = throwaway(source, out / "trial.sqlite", [item["id"] for item in items])
    finally:
        source.close()

    since = clock.utc_iso()
    client = make_client(api_key=key, base_url=BASE, timeout=float(config.settings()["ai"]["timeout_s"]), max_retries=0)
    one, problem = OneCall(client, entry, out), ""
    print("Asking now; this can take several minutes. Do not stop it: a stopped call can still be billed.", flush=True)
    try:
        problem = analyse(target, items, settings, one, most * 2, seclist)
    except Exception as error:  # noqa: BLE001: the money is spent, so what it cost is reported whatever happened after
        target.rollback()
        problem = f"{type(error).__name__}: {redact.clean(str(error))}"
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
    lines = measured(one, len(items), before, after, waited, others(system_db, since)) + quality(target)
    if problem:
        lines.append(f"Problem: {problem}")
    claims = [line for item in items for line in report.article(target, item["id"])]
    (out / "claims.txt").write_text("\n".join(claims) + "\n", encoding="utf-8")
    (out / "result.json").write_text(json.dumps({
        "asked_at": since, "articles": [item["id"] for item in items], "model": entry["model"], "served": one.served,
        "finish": one.finish, "seconds": one.seconds, "tokens": one.usage, "list_price_peak_usd": list_price(one.usage, entry["model"]),
        "balance_before": before, "balance_after": after, "problem": problem}, default=str, ensure_ascii=False, indent=1),
        encoding="utf-8")
    target.close()
    print("\n".join(["", *lines, f"Files: {out} (result.json, claims.txt, answer.json, trial.sqlite). Delete the folder when done."]))
    return 1 if problem else 0


def main(argv: list[str] | None = None) -> int:
    try:
        return trial(arguments(argv))
    except (Refused, ai.AIError, budget.CostUnknown, config.UnsafePath) as error:
        print(f"Stopped, nothing was paid: {redact.clean(str(error))}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
