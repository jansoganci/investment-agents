"""Stored claims against my own labels: the gates that decide whether the enrichment is good enough. No model is asked.

The labels file (format `radar-labels.v3`, docs/radar_eval/) is kept in the data folder, never in git:

    {"articles": {"<article id>": {"set": "test", "article_kind": "driver", "claims": [{
         "quote": "a passage of the post", "entities": [{"type": "commodity", "canonical": "copper"}], "effect": "supply_down",
         "countable": true, "direction": {"metric": "supply_volume", "change": "down"}, "event": "A"}]}},
     "judgments": [{"article_id": 101, "claim_ref": "c1", "entity": "copper", "verdict": "right"}],
     "usage_readings": [{"stage": 1, "before_percent": 70, "after_percent": 68}]}

Two passes (docs/radar_eval/LABELING.md): the articles are labelled blind, then each counted signal and each entity with
evidence gets a verdict. An article of the `dev` set is never scored. A labelled claim is matched to a stored one of the same
article when one passage holds the other; `event` is any name, shared by the claims of one development."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime, timedelta
from itertools import combinations

from agents.eye.extract import slugify
from agents.eye.tags import tokens
from shared import clock
from shared.radar import aliases, checks, events, extract, impacts, replay, report

MARKS = {          # name: (pass mark, "max" or "min"); DECISIONS.md, 2026-12-28
    "counted_precision": (0.90, "min"), "false_confirmed": (0.03, "max"), "opposite_direction": (0.03, "max"),
    "wrong_entity": (0.05, "max"), "forced_class": (0, "max"), "claim_recall": (0.75, "min"),
    "counted_signal_recall": (0.70, "min"), "effect_correct": (0.85, "min"), "price_only_precision": (0.90, "min"),
    "price_only_recall": (0.90, "min"), "false_merge": (0.02, "max"), "missed_link": (0.20, "max"), "monthly_usd": (9.0, "max"),
}
SHOWN = ("wrong_scope", "rejected_share")          # shown and not a criterion of their own (a wrong one is not right)
ENOUGH_ARTICLES = 30                 # fewer can only fail a version
VERDICTS = ("right", "wrong_entity", "wrong_status", "wrong_direction", "wrong_scope", "not_in_quote", "forced_class",
            "unsure")
ENTITY_TYPES = ("commodity", "company", "region", "sector")
TOKEN_RATIO_MARK, WASTED_MARK, SHARE_MARK = 1.25, 0.10, 25


def _share(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def _name(kind: str, name: str) -> str:
    """An entity as compared: synonyms of a listed name are one; a company is compared without its legal words."""
    if kind == "company":
        return "-".join(sorted(tokens(name or ""))) or slugify(name or "")
    return slugify(aliases.group(kind, name or "")[0] or name or "")


def _match(label: dict, stored: list[dict]) -> dict | None:
    wanted = checks.plain(label.get("quote") or "")
    for claim in stored:
        quote = claim["quote"] or ""
        if wanted and quote and (wanted in quote or quote in wanted):
            return claim
    return None


def _monthly_cost(conn, now: datetime) -> float | None:
    """Dollars a month at today's volume, from what the answered articles really cost. A subscription costs nothing."""
    spent, asked = conn.execute(
        "SELECT sum(c.cost_usd), (SELECT count(*) FROM radar_enrichments WHERE status = 'ok') FROM ai_calls c "
        "JOIN runs r ON r.id = c.run_id WHERE r.job = 'radar-enrich'").fetchone()
    if not asked or spent is None:
        return None
    month = conn.execute("SELECT count(*) FROM articles WHERE created_at >= ?",
                         (clock.utc_iso(now - timedelta(days=30)),)).fetchone()[0]
    return spent / asked * month


def scored(labels: dict) -> dict[int, dict]:
    return {int(key): label for key, label in (labels.get("articles") or {}).items() if label.get("set", "test") != "dev"}


def known_names(conn) -> dict[str, set[str]]:
    """company key → the names that reached it without a decision of mine: a confirmed tag's symbol, or a counted claim."""
    out: dict = {}
    for name, symbol, exchange, us in conn.execute("SELECT tag, maps_to, exchange, us_listed FROM tags "
                                                   "WHERE status = 'confirmed' AND kind = 'company' AND maps_to IS NOT NULL"):
        key = f"company:us:{symbol.upper()}" if us else f"company:{slugify(exchange or '').upper()}:{symbol.upper()}"
        out.setdefault(key, set()).add(name)
    for subjects, in conn.execute("SELECT subjects FROM radar_claims"):
        for s in json.loads(subjects):
            if s["type"] == "company" and s.get("counted") is not False:
                out.setdefault(s["key"], set()).add(s["name"])
    return out


def identity(subject: dict, known: dict | None = None) -> tuple[str, str, frozenset]:
    """(type, what to call it, everything it is compared by). It follows the key, so a decision of mine changes what a subject
    is compared as, not only what it is called in a report."""
    kind, key = subject["type"], subject.get("key") or ""
    if kind == "company":
        if key.startswith("company:name:"):
            names = [key.split(":", 2)[2]]
        elif subject.get("mapped") == "same":
            names = sorted((known or {}).get(key, ()))
        else:
            names = [subject["name"]]
    else:
        names = [key.split(":", 1)[1].removeprefix("unlisted:") if key else subject["name"]]
    compared = [_name(kind, n) for n in names]
    return kind, (compared[0] if compared else key), frozenset(compared + ([key] if key else []))


def _is(kind: str, written: str, entity: tuple) -> bool:
    """Is a name (or a key) that I wrote this entity?"""
    return entity[0] == kind and (written in entity[2] or _name(kind, written) in entity[2])


def counted(claim: dict, known: dict | None = None) -> set[tuple]:
    """The entities (see `identity`) this claim counts a signal for."""
    keys = {row["entity"] for row in impacts.impacts([claim])
            if row["status"] == "confirmed" and row["basis"] in impacts.COUNTED}
    return {identity(s, known) for s in claim["subjects"] if s.get("key") in keys}


def _with_evidence(claim: dict, known: dict) -> set[tuple]:
    return {identity(s, known) for s in claim["subjects"] if s["type"] in ENTITY_TYPES and s.get("evidence") is not None}


def verdicts(labels: dict) -> dict[tuple, list]:
    """(article id, claim ref) → [(entity as written, my verdict)]. An unknown word is an error, not a silent skip."""
    out: dict = {}
    for item in labels.get("judgments") or []:
        word = item.get("verdict")
        if word not in VERDICTS:
            raise ValueError(f"unknown verdict {word!r}; use one of {', '.join(VERDICTS)}")
        out.setdefault((int(item["article_id"]), item.get("claim_ref")), []).append((item.get("entity") or "", word))
    return out


def verdict_of(judged: dict, article_id: int, ref: str, entity: tuple) -> str | None:
    return next((word for written, word in reversed(judged.get((article_id, ref), [])) if _is(entity[0], written, entity)), None)


def signals(conn, article_ids) -> dict[tuple, dict]:
    """(article id, claim ref, entity) → its claim, for every counted signal of these articles' current claims."""
    out, known = {}, known_names(conn)
    for article_id in article_ids:
        for claim in report.claims(conn, f"c.article_id = ? AND {report.CURRENT}", (article_id,)):
            for entity in counted(claim, known):
                out[(article_id, claim["ref"], entity)] = claim
    return out


def measure(conn, labels: dict, now: datetime | None = None) -> dict:
    """measure name → value, or None when the labels say nothing about it."""
    now = now or clock.now_utc()
    judged, known = verdicts(labels), known_names(conn)
    articles = produced = rejected = 0
    words: Counter = Counter()                  # verdicts of counted signals
    entities = wrong_entities = unjudged = 0
    claims_labelled = claims_found = wanted_signals = found_signals = 0
    effects = right = 0
    said = truly = both = 0                     # price_only
    matched: list[tuple[int, str]] = []         # (stored claim id, label event name)
    for article_id, label in scored(labels).items():
        row = conn.execute("SELECT article_kind FROM radar_enrichments WHERE article_id = ? AND status = 'ok' "
                           "ORDER BY id DESC LIMIT 1", (article_id,)).fetchone()
        if row is None:
            continue
        articles += 1
        stored = report.claims(conn, f"c.article_id = ? AND {report.CURRENT}", (article_id,))
        produced += len(stored)
        rejected += sum(c["verdict"] == "rejected" for c in stored)
        for claim in stored:
            for entity in counted(claim, known):
                word = verdict_of(judged, article_id, claim["ref"], entity)
                if word is None:
                    unjudged += 1
                else:
                    words[word] += 1
            for entity in _with_evidence(claim, known):
                word = verdict_of(judged, article_id, claim["ref"], entity)
                if word is not None and word != "unsure":
                    entities += 1
                    wrong_entities += word == "wrong_entity"
        if label.get("article_kind"):
            said += row[0] == "price_only"
            truly += label["article_kind"] == "price_only"
            both += row[0] == "price_only" and label["article_kind"] == "price_only"
        usable = [c for c in stored if c["verdict"] != "rejected"]
        for item in label.get("claims") or []:
            claims_labelled += 1
            claim = _match(item, usable)
            claims_found += claim is not None
            if item.get("effect"):
                effects += 1
                right += (claim["effect"] if claim else None) == item["effect"]
            direction = item.get("direction") or {}
            if item.get("countable") and direction:
                have = counted(claim, known) if claim else set()
                for entity in item.get("entities") or []:
                    if entity.get("type") not in ("commodity", "company"):
                        continue
                    wanted_signals += 1
                    found_signals += (any(_is(entity["type"], entity.get("canonical") or "", one) for one in have)
                                      and claim["metric"] == direction.get("metric")
                                      and claim["change"] == direction.get("change"))
            if claim and item.get("event"):
                matched.append((claim["id"], item["event"]))

    where = {claim: event for event, ids in events.memberships(conn).items() for claim in ids}
    merged = wrong = linked = missed = 0
    for (a, name_a), (b, name_b) in combinations(matched, 2):
        together = a in where and where.get(a) == where.get(b)
        if together:
            merged += 1
            wrong += name_a != name_b
        if name_a == name_b:
            linked += 1
            missed += not together
    decided = sum(words.values()) - words["unsure"]
    return {
        "articles": articles, "unjudged": unjudged, "unsure": words["unsure"], "judged_signals": decided,
        "right_signals": words["right"],
        "counted_precision": _share(words["right"], decided), "false_confirmed": _share(words["wrong_status"], decided),
        "opposite_direction": _share(words["wrong_direction"], decided), "wrong_entity": _share(wrong_entities, entities),
        "forced_class": words["forced_class"] if decided else None, "wrong_scope": _share(words["wrong_scope"], decided),
        "claim_recall": _share(claims_found, claims_labelled), "counted_signal_recall": _share(found_signals, wanted_signals),
        "effect_correct": _share(right, effects), "price_only_precision": _share(both, said),
        "price_only_recall": _share(both, truly), "false_merge": _share(wrong, merged), "missed_link": _share(missed, linked),
        "rejected_share": _share(rejected, produced), "monthly_usd": _monthly_cost(conn, now),
    }


def lines(values: dict) -> list[str]:
    out = [f"Test articles scored: {values['articles']}."
           + ("" if values["articles"] >= ENOUGH_ARTICLES else f" Below {ENOUGH_ARTICLES}: the gates can only fail, not pass."),
           f"Counted signals judged: {values['judged_signals']} · unsure {values['unsure']} · not judged yet "
           f"{values['unjudged']}." + (" The precision gates are not final." if values["unjudged"] else "")]
    for name, (mark, kind) in MARKS.items():
        value = values.get(name)
        if value is None:
            out.append(f"{name}: not measured")
            continue
        passed = value <= mark if kind == "max" else value >= mark
        shown = f"{value:.2f}" if isinstance(value, float) else str(value)
        out.append(f"{name}: {shown} ({'pass' if passed else 'FAIL'}, {kind} {mark})")
    for name in SHOWN:
        value = values.get(name)
        out.append(f"{name}: " + ("not measured" if value is None else f"{value:.2f} (shown, not a criterion)"))
    return out


# --- what the frozen rules are worth ---------------------------------------------------------------------------------------

def compare_rules(source, labels: dict, settings: dict) -> list[str]:
    """The stored answers scored twice, with the vetoes and wording downgrades of extract.v3 on and off; no model is asked. A
    rule is worth keeping when it takes away more wrong counted signals than right ones."""
    ids = list(scored(labels))
    found = {}
    for on in (True, False):
        target = sqlite3.connect(":memory:")
        try:
            replay.rebuild(source, target, settings, vetoes=on, worded=on)
            current = signals(target, ids)
            flags = {(c["article_id"], c["ref"]): c["reasons"] for c in report.claims(target)}
            found[on] = (current, flags)
        finally:
            target.close()
    (kept, flags), (free, _) = found[True], found[False]
    extra = sorted(set(free) - set(kept))
    if not extra:
        return ["Rules on and off count the same signals on the test set: nothing to judge between them."]
    judged = verdicts(labels)
    tally: dict[str, Counter] = {}
    missing = []
    for key in extra:
        word = verdict_of(judged, *key)
        if word is None:
            missing.append(key)
        outcome = "not judged" if word is None else "unsure" if word == "unsure" else "right" if word == "right" else "wrong"
        for rule in flags.get(key[:2]) or ["(no reason recorded)"]:
            tally.setdefault(rule, Counter())[outcome] += 1
    out = [f"Without the rules {len(extra)} more signal(s) would be counted. Taken away by rule:"]
    for rule, seen in sorted(tally.items()):
        verdict = "not decided" if seen["not judged"] else "keep" if seen["wrong"] > seen["right"] else "remove"
        out.append(f"  {rule}: wrong {seen['wrong']}, right {seen['right']}, unsure {seen['unsure']}, not judged "
                   f"{seen['not judged']} → {verdict}")
    if missing:
        out.append("To judge these too:")
        out += [f"  article {a} · {ref} · {entity[1]} · \"{free[(a, ref, entity)]['quote']}\"" for a, ref, entity in missing]
    return out


def to_judge(conn, labels: dict) -> list[str]:
    """The counted signals that have no verdict yet (the second pass)."""
    judged = verdicts(labels)
    open_ = [(key, claim) for key, claim in sorted(signals(conn, scored(labels)).items()) if verdict_of(judged, *key) is None]
    if not open_:
        return []
    return ["Counted signals without a verdict:"] + [
        f"  article {a} · {ref} · {entity[1]} · {claim['metric'] or '-'} {claim['change'] or ''} · \"{claim['quote']}\""
        for (a, ref, entity), claim in open_]


# --- what it costs of the subscription -------------------------------------------------------------------------------------

def consumption(conn, labels: dict, values: dict, now: datetime | None = None) -> list[str]:
    now = now or clock.now_utc()
    out = ["Subscription use (tokens as the executor reports them):"]
    dev = [int(k) for k, v in (labels.get("articles") or {}).items() if v.get("set") == "dev"]
    per_version = {}
    new, before = extract.SCHEMA_VERSION, extract.SCHEMA_VERSION - 1
    if dev:
        marks = ", ".join("?" * len(dev))
        for version in (before, new):
            made, articles = conn.execute(
                "SELECT sum(coalesce(output_tokens, 0) + coalesce(reasoning_tokens, 0)), sum(articles) FROM radar_executor_calls "
                "WHERE purpose = 'extract' AND outcome = 'ok' AND output_tokens IS NOT NULL AND run_id IN (SELECT run_id FROM "
                f"radar_enrichments WHERE status = 'ok' AND schema_version = ? AND article_id IN ({marks}))",
                (version, *dev)).fetchone()
            if articles:
                per_version[version] = made / articles
    if len(per_version) == 2 and per_version[before]:
        ratio = per_version[new] / per_version[before]
        out.append(f"  output + reasoning tokens per dev article, v{new} / v{before}: {ratio:.2f} "
                   f"({'pass' if ratio <= TOKEN_RATIO_MARK else 'FAIL'}, max {TOKEN_RATIO_MARK})")
    else:
        out.append(f"  output + reasoning tokens per dev article, v{new} / v{before}: not measured")

    total, wasted, used = conn.execute(
        "SELECT count(*), sum(outcome != 'ok'), sum(coalesce(input_tokens, 0) + coalesce(output_tokens, 0)) "
        "FROM radar_executor_calls").fetchone()
    most = conn.execute("SELECT max(n) FROM (SELECT count(*) AS n FROM radar_executor_calls WHERE purpose = 'link' "
                        "AND run_id IS NOT NULL GROUP BY run_id)").fetchone()[0]
    out.append(f"  linking calls in one run, at most seen: {most or 0} ({'pass' if (most or 0) <= 1 else 'FAIL'}, max 1)")
    if total:
        share = (wasted or 0) / total
        out.append(f"  calls without a usable answer: {share:.2f} of {total} ({'pass' if share <= WASTED_MARK else 'FAIL'}, "
                   f"max {WASTED_MARK})")
    if values.get("right_signals"):
        out.append(f"  input + output tokens per right counted signal: {(used or 0) / values['right_signals']:.0f} (compare "
                   "between stages)")

    spent = sum(abs(r["after_percent"] - r["before_percent"]) for r in labels.get("usage_readings") or []      # used or left
                if r.get("before_percent") is not None and r.get("after_percent") is not None)
    answered = conn.execute("SELECT count(DISTINCT article_id) FROM radar_enrichments WHERE status = 'ok' "
                            "AND schema_version = ?", (new,)).fetchone()[0]
    if spent and answered:
        days = labels.get("allowance_period_days") or 7
        month = conn.execute("SELECT count(*) FROM articles WHERE created_at >= ?",
                             (clock.utc_iso(now - timedelta(days=30)),)).fetchone()[0]
        projected = spent / answered * month * days / 30
        out.append(f"  projected use per {days} days at the last 30 days' volume: {projected:.0f}% of the allowance "
                   f"({'within' if projected <= SHARE_MARK else 'over'} the proposed {SHARE_MARK}%; you set the limit)")
    else:
        out.append("  projected use: not measured (add usage_readings to the labels file)")
    return out
