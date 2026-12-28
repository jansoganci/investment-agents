"""Structured extraction from new articles (shadow mode): a batch of articles per question, checked in code, stored locally.
Nothing here is published, and no score, card or rule of any agent changes. docs/RADAR_ENRICHMENT.md.

The queue is in the database: articles saved from `since` on, plus the ones named with `--ids`, minus those answered. A run
that stops (limit, interrupt, error) leaves the rest for the next one. A run with `--ids` asks about those only.

Off unless `radar.enrich.enabled` is true AND `radar.enrich.executor` names who answers. With `since: null` nothing is taken
by itself. An unchanged article is never asked twice; a new prompt or schema version takes an old article only when it is
named (`--ids`)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta

from agents.eye.tags import tokens
from shared import clock
from shared.radar import calls, checks, events, executor as executors, extract, lock, mention
from shared.radar.entities import Resolver
from shared.radar.executor import Failed
from shared.radar.view import cfg, window_day

JOB = "radar-enrich"
LOCK_FILE = "radar-enrich.lock"
TRY_WEIGHT = {"started": 1, "not_sent": -1, "interrupted": -1}
# The try is given back ('interrupted') when a failure says nothing about the article: the provider or the machine failed
# (INFRA), or a whole batch gave nothing usable and nobody can tell whose text did it (BATCH: its articles are asked alone).
INFRA = "infrastructure"
BATCH = "batch_"
INFRA_ALONE = 2              # so many infrastructure failures in a row: ask alone, and after the others


@dataclass
class Stats:
    ok: int = 0
    failed: int = 0
    claims: int = 0
    rejected: int = 0
    cut: int = 0                 # articles without text, not attempted
    deferred: int = 0            # given back without a try: infrastructure, or a batch with nothing usable
    waiting: int = 0
    note: str = ""
    links: events.Stats | None = None


def _insert(conn, row: dict) -> int:
    names = ", ".join(row)
    return conn.execute(f"INSERT INTO radar_enrichments ({names}) VALUES ({', '.join('?' * len(row))})", tuple(row.values())).lastrowid


def _log(conn, run_id, item: dict, status: str, now: datetime, **extra) -> int:
    return _insert(conn, {"article_id": item["id"], "input_hash": item["hash"], "prompt_version": extract.PROMPT_VERSION,
                          "schema_version": extract.SCHEMA_VERSION, "status": status, "run_id": run_id,
                          "created_at": clock.utc_iso(now), **extra})


def _names(value: str | None) -> list[str]:
    try:
        return [n for n in json.loads(value or "[]") if isinstance(n, str)]
    except (ValueError, TypeError):
        return []


def prepare(row: tuple, max_chars: int) -> dict:
    """What would be sent about one article."""
    article_id, title, text, published, created, tags, missing, companies = row
    published_day = window_day(published, None) if published else None
    full = (text or "").strip()
    source = full[:max_chars]
    post = extract.post(title, published_day, source)
    names, listed = _names(tags), _names(companies)          # the post's tags; the companies the Eye found in it
    return {"id": article_id, "title": title, "day": published_day, "tags": names, "companies": listed, "source": source,
            "post": post,
            "cut": len(full) > max_chars, "missing": bool(missing) or not full,
            "hash": hashlib.sha256(json.dumps(post, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()}


def _history(conn) -> dict:
    """article id → its rows, oldest first: (input hash, prompt version, schema version, status, time, reason)."""
    out: dict = {}
    for article_id, digest, prompt, schema, status, created, reason in conn.execute(
            "SELECT article_id, input_hash, prompt_version, schema_version, status, created_at, reason "
            "FROM radar_enrichments ORDER BY id"):
        out.setdefault(article_id, []).append((digest, prompt, schema, status, clock.parse_utc(created), reason))
    return out


def _of_input(item: dict, rows: list) -> list:
    """The rows about this input under the current prompt and schema version."""
    return [r for r in rows if r[:3] == (item["hash"], extract.PROMPT_VERSION, extract.SCHEMA_VERSION)]


def _infra_streak(rows: list) -> int:
    """How many of the latest tries of this input in a row ended in an infrastructure failure."""
    streak = 0
    for row in reversed(rows):
        if row[3] == "interrupted" and row[5] == INFRA:
            streak += 1
        elif row[3] != "started":
            break
    return streak


def _ask_alone(rows: list) -> bool:
    """Has this input's last verdict been a failure, or does it keep breaking the run it is in?"""
    verdicts = [r for r in rows if r[3] in ("ok", "failed") or (r[5] or "").startswith(BATCH)]
    return bool(verdicts) and verdicts[-1][3] != "ok" or _infra_streak(rows) >= INFRA_ALONE


def _due(item: dict, rows: list, settings: dict, now: datetime, named: bool) -> bool:
    versions = (extract.PROMPT_VERSION, extract.SCHEMA_VERSION)
    same_input = [r for r in rows if r[0] == item["hash"]]
    if any(r[3] == "ok" and (not named or (r[1], r[2]) == versions) for r in same_input):
        return False
    mine = _of_input(item, rows)
    if item["missing"]:
        return not any(r[3] == "not_attempted" for r in mine)
    if not mine:
        return settings["max_attempts"] > 0
    if sum(TRY_WEIGHT.get(r[3], 0) for r in mine) >= settings["max_attempts"]:
        return False
    waits = mine[-1][3] == "failed" or _infra_streak(mine) >= settings["max_attempts"]
    return not waits or now - mine[-1][4] >= timedelta(hours=settings["hours_between"])


def queued(conn) -> set[int]:
    """The articles named for the current prompt and schema version. A new version takes none of them again by itself."""
    return {row[0] for row in conn.execute("SELECT article_id FROM radar_queue WHERE prompt_version = ? AND schema_version = ?",
                                           (extract.PROMPT_VERSION, extract.SCHEMA_VERSION))}


def enqueue(conn, run_id, ids: list[int], now: datetime) -> None:
    """Keep the named articles in the queue, so that a run that stops early is taken up later without them being named again."""
    have = queued(conn)
    for article_id in dict.fromkeys(ids):
        if article_id not in have and conn.execute("SELECT 1 FROM articles WHERE id = ?", (article_id,)).fetchone():
            conn.execute("INSERT INTO radar_queue (article_id, prompt_version, schema_version, run_id, created_at) "
                         "VALUES (?, ?, ?, ?, ?)",
                         (article_id, extract.PROMPT_VERSION, extract.SCHEMA_VERSION, run_id, clock.utc_iso(now)))
    conn.commit()


def pending(conn, settings: dict, now: datetime, ids: list[int] | None = None) -> list[dict]:
    """What may be asked now, oldest first: the queue, or only `ids` when articles are named."""
    since = str(settings["since"]) if settings["since"] else None
    named = set(ids) if ids is not None else queued(conn)
    if not named and (ids is not None or since is None):
        return []
    history = _history(conn)
    out = []
    for row in conn.execute("SELECT id, title, full_text, published_at, created_at, tags, text_missing, companies FROM articles "
                            "ORDER BY created_at, id"):
        new = ids is None and since is not None and window_day(None, row[4]) >= since
        if not new and row[0] not in named:
            continue
        item = prepare(row, settings["max_input_chars"])
        rows = history.get(item["id"], [])
        if _due(item, rows, settings, now, row[0] in named):
            item["again"] = _ask_alone(_of_input(item, rows))
            item["last"] = _infra_streak(_of_input(item, rows)) >= INFRA_ALONE
            out.append(item)
    return sorted(out, key=lambda item: item["last"])     # oldest first; one that keeps breaking runs holds nobody up


def _asked_today(conn, now: datetime) -> int:
    today, count = clock.today_local(now), 0
    for status, created in conn.execute("SELECT status, created_at FROM radar_enrichments WHERE status IN ('started', 'not_sent') "
                                        "AND created_at >= ?", (clock.utc_iso(now - timedelta(days=2)),)):
        if clock.today_local(clock.parse_utc(created)) == today:
            count += 1 if status == "started" else -1
    return count


def _close_dead_runs(conn, run_id, now: datetime) -> None:
    """Only under the lock: a 'started' row with nothing after it was left by a run that died. The try is given back."""
    for article_id, rows in _history(conn).items():
        digest, prompt, schema, status, _, _ = rows[-1]
        if status == "started":
            _insert(conn, {"article_id": article_id, "input_hash": digest, "prompt_version": prompt, "schema_version": schema,
                           "status": "interrupted", "reason": "run_died", "run_id": run_id, "created_at": clock.utc_iso(now)})
    conn.commit()


def _reporters(claim: dict) -> list[dict]:
    """A bank, agency or newspaper that only says something is not what the claim is about."""
    who = tokens(claim.get("source_name") or "")
    if claim.get("source_class") != "secondary" or not who:
        return claim["subjects"]
    def is_it(s):           # by the English name, or by the words of the post ("Ajansı" for "Agency")
        return who in (tokens(s["name"]), tokens(mention.without_endings(s.get("mention") or "")))
    return [{**s, "role": "source_analyst"} if s["type"] == "company" and s["role"] in ("subject", "direct") and is_it(s) else s
            for s in claim["subjects"]]


def _store_claims(conn, enrichment_id: int, item: dict, article_kind: str, claims: list, resolver: Resolver, stamp: str,
                  *, vetoes: bool = True, worded: bool = True) -> int:
    """Check every claim, give its subjects keys, store it. Returns how many were rejected. `vetoes` and `worded` turn the
    frozen rules off for a v3 answer: the evaluation measures them that way (evaluate.py); a run never does."""
    rejected = 0
    companies = item["companies"] + [s["name"] for claim in claims for s in claim["subjects"] if s["type"] == "company"]
    # who only reports competes with nobody when a company has to be told from the others
    reporters = [tokens(c.get("source_name") or "") for c in claims if c.get("source_class") == "secondary"]
    reporters += [tokens(s["name"]) for c in claims for s in c["subjects"] if s["role"] == "source_analyst"]
    for number, claim in enumerate(claims, 1):
        old = claim.get("version") == 2
        claim = checks.check_claim(claim, number, article_kind, item["source"], item["day"], worded or old)
        claim = checks.compared(claim, item["title"], item["source"])
        claim["article_kind"] = article_kind
        if (claim.get("version") or 0) >= 4:
            claim["subjects"] = _reporters(claim)
        subjects = []
        for subject in claim["subjects"]:
            if old:
                found, code = resolver.resolve(subject, item["title"], item["source"], item["tags"], claim, companies)
            else:
                found, code = resolver.resolve_v3(subject, claim, item["title"], item["source"], article_kind, vetoes,
                                                  companies, reporters)
            if found:
                subjects.append(found)
            if code and code not in claim["reasons"]:
                claim["reasons"].append(code)
        if item["cut"]:
            claim["reasons"].append("input_cut")
        claim = checks.finish(claim)
        rejected += claim["verdict"] == "rejected"
        row = {name: claim.get(name) for name in (
            "ref", "kind", "attribution", "state", "effect", "cause", "metric", "change", "source_name", "source_class", "quote",
            "quote_start", "value_text", "unit", "currency", "period_text", "anchor", "country", "happened_on", "verdict")}
        row.update(enrichment_id=enrichment_id, article_id=item["id"], subjects=json.dumps(subjects, ensure_ascii=False),
                   reasons=json.dumps(claim["reasons"]), created_at=stamp)
        if not old:                                          # `reading` is what marks a v3 claim (events.py)
            row.update({name: claim.get(name) for name in (
                "development", "reading", "cause_quote", "measure", "movement", "product", "product_relation", "market", "compared_to")})
        conn.execute(f"INSERT INTO radar_claims ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    return rejected


def batches(todo: list[dict], size: int, max_chars: int) -> list[list[dict]]:
    """Fresh articles together, up to `size` and `max_chars` of text; one that failed before is asked alone."""
    out, open_batch, chars = [], [], 0
    for item in todo:
        if item["again"]:
            if item.get("last") and open_batch:          # one that keeps breaking runs goes after everything before it
                out.append(open_batch)
                open_batch, chars = [], 0
            out.append([item])
            continue
        length = len(item["source"])
        if open_batch and (len(open_batch) >= size or chars + length > max_chars):
            out.append(open_batch)
            open_batch, chars = [], 0
        open_batch.append(item)
        chars += length
    return out + ([open_batch] if open_batch else [])


def _take(conn, run, batch: list, answer, resolver: Resolver, now: datetime, stats: Stats) -> None:
    """Store what one answer says about each article of its batch."""
    def fail(item, reason):
        _log(conn, run.id, item, "failed", now, reason=reason, model=answer.recorded, answer=answer.text)
        stats.failed += 1

    try:
        entries = extract.parse(answer.text, len(batch))
    except extract.BadAnswer as bad:
        if len(batch) == 1:
            fail(batch[0], bad.reason)
            return
        for item in batch:
            _log(conn, run.id, item, "interrupted", now, reason=BATCH + bad.reason, model=answer.recorded, answer=answer.text)
        stats.deferred += len(batch)
        return
    for number, item in enumerate(batch, 1):
        if number not in entries or entries[number] is None:
            fail(item, "bad_schema" if number in entries else "not_answered")
            continue
        article_kind, own, claims = entries[number]
        enrichment = _log(conn, run.id, item, "ok", now, model=answer.recorded, article_kind=article_kind, answer=own)
        stats.rejected += _store_claims(conn, enrichment, item, article_kind, claims, resolver, clock.utc_iso(now))
        stats.claims += len(claims)
        stats.ok += 1


def _extract(conn, run, asker: calls.Asker, resolver: Resolver, todo: list, settings: dict, fixed, stats: Stats) -> None:
    todo = todo[:settings["per_run_max"]]
    for item in todo:
        if item["missing"]:
            _log(conn, run.id, item, "not_attempted", fixed or clock.now_utc(), reason="text_missing")
            stats.cut += 1
    conn.commit()
    for batch in batches([i for i in todo if not i["missing"]], max(1, settings["batch_size"]), settings["batch_max_chars"]):
        now = fixed or clock.now_utc()
        room = settings["per_day_max"] - _asked_today(conn, now)
        if room <= 0:
            stats.note = f"the daily limit is reached ({settings['per_day_max']}); nothing more was asked"
            break
        batch, began = batch[:room], []

        def started():
            began.extend(_log(conn, run.id, item, "started", now) for item in batch)

        try:
            answer = asker.ask(conn, run, extract.SYSTEM, extract.payload([i["post"] for i in batch]), settings["max_tokens"], now,
                               started, schema=extract.SCHEMA, purpose="extract", articles=len(batch))
        except calls.Stop as stop:
            if began:
                for item in batch:
                    _log(conn, run.id, item, "not_sent", now, reason=stop.reason)
                conn.commit()
            stats.note = str(stop)
            break
        except Failed as error:
            of_input = error.cut or error.content
            reason = "all_models_cut" if error.cut else "model_acted" if error.content else INFRA
            if of_input and len(batch) == 1:
                _log(conn, run.id, batch[0], "failed", now, reason=reason)
                stats.failed += 1
            else:
                for item in batch:
                    _log(conn, run.id, item, "interrupted", now, reason=BATCH + reason if of_input else reason)
                stats.deferred += len(batch)
            conn.commit()
            if of_input:
                continue                        # this batch only
            stats.note = f"stopped (infrastructure, no try used): {error}"
            break
        _take(conn, run, batch, answer, resolver, now, stats)
        conn.commit()
        if asker.blocked:
            stats.note = asker.blocked
            break


def _scope(conn, taken: list[int], ids: list[int] | None, limit: int | None) -> set[int]:
    """The articles a limited run may link: those it took, then those named whose claims still wait; at most `limit`. The
    backlog of other articles is left alone, so it can cause no model call."""
    out = list(taken)
    if ids is not None:
        out += [c["article_id"] for c in events.waiting(conn, set(ids))]
    out = list(dict.fromkeys(out))
    return set(out if limit is None else out[:limit])


def off_reason(settings: dict, executor) -> str | None:
    if not settings["enabled"]:
        return "Off (radar.enrich.enabled is false). Nothing was asked."
    if executor is None:
        return (f"No executor is chosen (radar.enrich.executor is '{settings['executor']}'). Nothing was asked. "
                "'codex' uses the ChatGPT subscription, 'api' is the paid one.")
    problem = executor.problem()
    return f"{problem} Nothing was asked." if problem else None


def enrich_pending(conn, run, *, now: datetime | None = None, executor=None, seclist=None, ids: list[int] | None = None,
                   limit: int | None = None, max_calls: int | None = None) -> Stats:
    """Extract, then link into events. A model, budget or quota problem never raises. With `ids` or `limit` the run is about
    its own articles only, in both steps. `max_calls` can lower the set limit, never raise it. `now` and `executor` are for
    tests."""
    radar = cfg()
    settings = radar["enrich"]
    executor = executor or executors.chosen(settings)
    stats = Stats()
    off = off_reason(settings, executor)
    if off:
        stats.note = off
        return stats
    if limit is not None:
        settings = {**settings, "per_run_max": min(limit, settings["per_run_max"])}
    cap = settings["max_calls_per_run"] if max_calls is None else min(max_calls, settings["max_calls_per_run"])
    asker = calls.Asker(executor, radar["ai"]["monthly_max_usd"], settings["quota_wait_hours"], cap)
    with lock.single_run(LOCK_FILE) as ours:
        if not ours:
            stats.note = "another enrichment run is at work (or the lock could not be taken); nothing was asked"
            return stats
        start = now or clock.now_utc()
        _close_dead_runs(conn, run.id, start)
        if ids:
            enqueue(conn, run.id, ids, start)                           # kept even while paused
        paused = asker.paused_until(conn, start)
        todo = []
        if paused:
            stats.note = f"paused until {clock.utc_iso(paused)}: the {executor.name} limit was reached"
        else:
            todo = pending(conn, settings, start, ids)                  # named: these only; else the whole queue
            _extract(conn, run, asker, Resolver(conn, seclist), todo, settings, now, stats)
        scope = None
        if ids is not None or limit is not None:
            taken = [item["id"] for item in todo[:settings["per_run_max"]]]
            scope = _scope(conn, taken, ids, None if limit is None else settings["per_run_max"])
        stats.links = events.assign(conn, run, asker, settings, now, scope)  # linking by code costs nothing, paused or not
        stats.waiting = len(pending(conn, settings, now or clock.now_utc(), ids))
    return stats
