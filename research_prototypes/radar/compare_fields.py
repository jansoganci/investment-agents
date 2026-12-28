"""Which fields of the extraction answer could code produce, and what would each change cost? Experimental, read-only, free.

    uv run python -m research_prototypes.radar.compare_fields --db FILE [--labels FILE] [--all]

    --db FILE       the database with the stored extract.v4 answers (opened read-only)
    --labels FILE   labels in the format of docs/radar_eval (shared/radar/evaluate.py): each signal then shows my verdict
    --all           list every gained and lost signal (else at most 12 of each)

Each stored answer is rewritten in memory as the model would have been asked for less: a field is replaced by what code derives.
The rewritten answer still fits today's schema, so today's checks, linking and counting rules run on it unchanged. The counted
signals are then compared with those of the untouched answers. No model is asked and nothing is written.

What this cannot show: how a model answers a shorter prompt. It shows only what code would make of the same answers."""

from __future__ import annotations

import argparse
import copy
import json
import re
import sqlite3
import sys
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from shared import db as dbmod
from shared.bulletin import check
from shared.radar import checks, evaluate, extract, impacts, mention, replay, report, view, wording

SHOWN = 12
_SENTENCE = re.compile(r"(?<=[.!?…])\s+")
FAMILY = {metric: family for family, metric in wording._EFFECT_METRIC.items()}
UNREAD = ("unit", "currency", "period_text", "cause_quote", "value_text")


# --- what code derives. Each takes (claim, title, text) and changes the claim ----------------------------------------------

def effect(claim: dict, title: str, text: str) -> None:
    """From `metric` and `movement`; nothing else says which way something went."""
    way, family = extract.CHANGE_OF.get(claim["movement"]), FAMILY.get(claim["metric"])
    moved = claim["movement"] not in checks.NO_CHANGE and way in ("up", "down")
    claim["effect"] = f"{family}_{way}" if family and moved else "none"


def driver(claim: dict, title: str, text: str) -> None:
    """The derived effect, and a claim that has a price pressure is a driver whatever the model called it."""
    effect(claim, title, text)
    if claim["kind"] in ("figure", "statement", "observation") and claim["effect"] in impacts.PRESSURE:
        claim["kind"] = "driver"


def context(claim: dict, title: str, text: str) -> None:
    """The sentence of the last mention written BEFORE the passage: in its own paragraph, else in the nearest one above, else the
    title. A name written only after the passage supports nothing, also when it stands in the passage's own paragraph or sentence."""
    quote = checks.plain(claim["quote"])
    paragraphs = [part for part in map(checks.plain, text.split("\n")) if part]
    end = next((i for i, part in enumerate(paragraphs) if quote and quote in part), None)
    places = [] if end is None else [(paragraphs[end], paragraphs[end].find(quote))]
    places += [(part, len(part)) for part in reversed(paragraphs[:end or 0])] + [(checks.plain(title), len(checks.plain(title)))]
    for subject in claim["subjects"]:
        subject["context_quote"] = None
        name = mention.usable(subject["mention"])
        if name and not mention.whole(name, quote):
            subject["context_quote"] = next(filter(None, (_sentence(part, name, limit) for part, limit in places)), None)


def _sentence(part: str, name: str, limit: int) -> str | None:
    """The sentence of the last `name` that ends at or before `limit`, or None. At most `extract.MAX_TEXT` characters around the
    name: a longer field is cut when the answer is read."""
    said = [m for m in re.finditer(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", part) if m.end() <= limit]
    if not said:
        return None
    at = said[-1].start()
    start = max((m.end() for m in _SENTENCE.finditer(part) if m.end() <= at), default=0)
    stop = min((m.start() for m in _SENTENCE.finditer(part) if m.start() >= said[-1].end()), default=len(part))
    if stop - start > extract.MAX_TEXT:
        start = max(start, at - extract.MAX_TEXT // 2)
        stop = min(stop, start + extract.MAX_TEXT)
    return part[start:stop].strip()


def role(claim: dict, title: str, text: str) -> None:
    """One role for all: `affects` already says whose measure it is, and code finds who only reports (enrich._reporters)."""
    for subject in claim["subjects"]:
        subject["role"] = "subject"


def unread(claim: dict, title: str, text: str) -> None:
    claim.update(dict.fromkeys(UNREAD))


def status(claim: dict, title: str, text: str) -> None:
    """`attribution` and `state` as one word, read back into the two."""
    said, state = claim["attribution"], claim["state"]
    one = said if said != "fact" else state or "unclear"
    claim["attribution"] = one if one in ("allegation", "opinion", "forecast") else "fact"
    claim["state"] = None if one in ("allegation", "opinion", "unclear") else one


def everything(claim: dict, title: str, text: str) -> None:
    for change in (driver, context, role, unread, status):
        change(claim, title, text)


VARIANTS = (
    ("effect", "`effect` from metric + movement", effect),
    ("effect + kind", "… and a claim with price pressure is a driver", driver),
    ("context_quote", "the sentence of the mention found by code", context),
    ("role", "`role` left out", role),
    ("unread fields", "unit, currency, period_text, cause_quote, value_text left out", unread),
    ("status", "`attribution` + `state` as one field", status),
    ("all together", "every change above", everything),
)


# --- running the rules on a rewritten copy ----------------------------------------------------------------------------------

def light_copy(source, change=None) -> sqlite3.Connection:
    """The newest answers and what the replay reads beside them, in memory; every claim passed through `change`."""
    out = sqlite3.connect(":memory:")
    dbmod.upgrade(out)
    latest = replay._latest(source)
    marks = ", ".join("?" * len(latest))
    replay._copy(source, out, "tags")
    replay._copy(source, out, "articles", f"id IN (SELECT article_id FROM radar_enrichments WHERE id IN ({marks}))", tuple(latest))
    if source.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'radar_mappings'").fetchone():
        replay._copy(source, out, "radar_mappings")
    replay._copy(source, out, "radar_claims", f"enrichment_id IN ({marks})", tuple(latest))
    replay._copy(source, out, "radar_events")
    replay._copy(source, out, "radar_event_claims")
    posts = {row[0]: row[1:] for row in out.execute("SELECT id, title, full_text FROM articles")}
    cursor = source.execute(f"SELECT * FROM radar_enrichments WHERE id IN ({marks})", tuple(latest))
    names = [d[0] for d in cursor.description]
    for values in cursor.fetchall():
        row = dict(zip(names, values))
        if change and row["schema_version"] == extract.SCHEMA_VERSION:
            row["answer"] = rewritten(row["answer"], change, *posts[row["article_id"]])
        out.execute(f"INSERT INTO radar_enrichments ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})", tuple(row.values()))
    out.commit()
    return out


def rewritten(answer: str | None, change, title: str | None, text: str | None) -> str | None:
    if extract.stored(answer) is None:
        return answer
    entry = copy.deepcopy(json.loads(answer))
    for claim in entry["claims"]:
        change(claim, title or "", text or "")
    if not extract.matches(entry, extract.ARTICLE_SCHEMA):
        raise AssertionError("a rewritten answer must still fit today's schema")
    return json.dumps(entry, ensure_ascii=False)


def signals(source, settings: dict, change=None) -> tuple[dict, dict]:
    """({(article, stored claim id, entity, metric, basis, direction): its claim}, what the labels say of this version's input)."""
    light, target = light_copy(source, change), sqlite3.connect(":memory:")
    try:
        built = replay.rebuild(light, target, settings)
        found = {}
        for claim in report.claims(target):
            for row in impacts.impacts([claim]):
                if row["status"] == "confirmed" and row["basis"] in impacts.COUNTED:
                    found[(claim["article_id"], built.before.get(claim["id"], -claim["id"]), row["entity"], row["metric"],
                           row["via"] or row["basis"], row["direction"])] = claim
        return found, {"known": evaluate.known_names(target), "skipped": built.skipped}
    finally:
        light.close()
        target.close()


@contextmanager
def without_adjective_fix():
    """The forecast filter as it was before "koklaşabilir kömür" was read as an adjective."""
    kept = wording._ADJECTIVE
    wording._ADJECTIVE = re.compile(r"(?!)")
    try:
        yield
    finally:
        wording._ADJECTIVE = kept


# --- the report -------------------------------------------------------------------------------------------------------------

def verdict(key: tuple, claim: dict, judged: dict, known: dict) -> str:
    """My verdict on this entity of this claim: "right", "unsure", "not judged", or the kind of mistake."""
    subject = next(s for s in claim["subjects"] if s["key"] == key[2])
    return evaluate.verdict_of(judged, key[0], claim["ref"], evaluate.identity(subject, known)) or "not judged"


def summary(found: dict, judged: dict, known: dict) -> str:
    said = Counter(verdict(key, claim, judged, known) for key, claim in found.items())
    right, unsure, unknown = said.pop("right", 0), said.pop("unsure", 0), said.pop("not judged", 0)
    return f"right {right}, wrong {sum(said.values())}, unsure {unsure}, not judged {unknown}"


def difference(name: str, note: str, now: dict, new: dict, judged: dict, known: dict, everything_: bool) -> list[str]:
    gained = {k: new[k] for k in sorted(set(new) - set(now))}
    lost = {k: now[k] for k in sorted(set(now) - set(new))}
    lines = ["", f"{name}: {note}", f"  signals {len(now)} → {len(new)} · gained {len(gained)}, lost {len(lost)}"]
    for word, part in (("gained", gained), ("lost", lost)):
        if judged and part:
            lines.append(f"  {word}: {summary(part, judged, known)}")
        shown = list(part.items())[: None if everything_ else SHOWN]
        for key, claim in shown:
            said = f" [{verdict(key, claim, judged, known)}]" if judged else ""
            lines.append(f"    {'+' if word == 'gained' else '-'} article {key[0]} · {claim['ref']} · {key[2]} · {key[3]} "
                         f"({key[4]}) {key[5]}{said} · \"{(claim['quote'] or '')[:90]}\"")
        if len(part) > len(shown):
            lines.append(f"    … {len(part) - len(shown)} more (--all)")
    return lines


def entries(source) -> list[tuple[int, dict]]:
    out = []
    for i in replay._latest(source):
        article, version, answer = source.execute("SELECT article_id, schema_version, answer FROM radar_enrichments WHERE id = ?",
                                                  (i,)).fetchone()
        if version == extract.SCHEMA_VERSION and extract.stored(answer):
            out.append((article, json.loads(answer)))
    return out


def smaller(claim: dict) -> dict:
    """The claim in the proposed shape: groups of fields become one null when there is nothing to say."""
    pair = lambda first, second, a, b: {a: claim[first], b: claim[second]} if claim[first] else None      # noqa: E731
    return {**{name: claim[name] for name in ("development", "kind", "measure", "metric", "movement")},
            "product": pair("product", "product_relation", "name", "relation"), "market": claim["market"],
            "compared": pair("compared_to", "compared_words", "to", "words"),
            "status": claim["attribution"] if claim["attribution"] != "fact" else claim["state"] or "unclear",
            "reading": claim["reading"], "cause": claim["cause"], "source": pair("source_name", "source_class", "name", "class"),
            **{name: claim[name] for name in ("quote", "anchor", "country", "happened_on")},
            "subjects": [{name: s[name] for name in ("type", "canonical", "mention", "refers_by", "affects")}
                         for s in claim["subjects"]]}


def contents(source) -> list[str]:
    """What the stored answers are made of."""
    claims = [claim for _, entry in entries(source) for claim in entry["claims"]]
    if not claims:
        return []
    share = lambda n: f"{n} ({n / len(claims):.0%})"      # noqa: E731
    size = lambda value: len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))     # noqa: E731
    opinions = [c for c in claims if "opinion" in (c["kind"], c["attribution"])]
    rest = [c for c in claims if c not in opinions]
    still = [c for c in rest if c["kind"] == "statement" and extract.CHANGE_OF.get(c["movement"]) not in ("up", "down")]
    seen = [c for c in rest if c["kind"] == "observation" and c["metric"] != "price"]
    valued = [c for c in claims if c["value_text"]]
    alone = [c for c in valued if len(check.facts(c["quote"], skip_years=True)) == 1]
    apart = [c for c in claims if (c["effect"] in impacts.PRESSURE) != (c["kind"] == "driver")]
    now, new = sum(map(size, claims)), sum(size(smaller(c)) for c in claims)
    return ["", f"What the {len(claims)} stored claims are made of (before any check):",
            f"  opinions, counted nowhere: {share(len(opinions))}",
            f"  statements without a movement: {share(len(still))}",
            f"  observations of something other than a price: {share(len(seen))}",
            f"  `kind` and `effect` disagree (a driver without price pressure, or pressure without a driver): {share(len(apart))}",
            f"  with a value_text: {share(len(valued))}; of these the quote holds exactly one figure in {len(alone)}",
            f"  characters a claim: {now / len(claims):.0f} now, {new / len(claims):.0f} in the proposed shape "
            f"({new / now - 1:+.0%}; characters, not tokens)"]


def consumption(source) -> list[str]:
    rows = source.execute("SELECT purpose, count(*), sum(articles), sum(input_tokens), sum(cached_input_tokens), sum(output_tokens), "
                          "sum(reasoning_tokens), sum(seconds) FROM radar_executor_calls GROUP BY purpose ORDER BY purpose").fetchall()
    show = lambda n: "not recorded" if n is None else f"{n:,.0f}"       # noqa: E731
    return ["", "What the recorded calls used:"] + [
        f"  {purpose}: {n} call(s), {articles} article(s) · input {show(into)} (cached {show(cached)}) · output {show(out)} "
        f"(thinking {show(thinking)}) · {show(seconds)} s" for purpose, n, articles, into, cached, out, thinking, seconds in rows]


def compare(source, settings: dict, labels: dict | None = None, everything_: bool = False) -> list[str]:
    stored = entries(source)
    if not stored:
        return ["No stored extract.v4 answer in this database: nothing to compare."]
    judged = evaluate.verdicts(labels) if labels else {}
    now, more = signals(source, settings)
    known = more["known"]
    lines = [f"{len(stored)} article(s) with an extract.v4 answer. No model was asked; the database was only read.",
             "Articles: " + ", ".join(str(article) for article, _ in stored),
             f"Counted signals under today's rules: {len(now)}" + (f" ({summary(now, judged, known)})" if judged else "")]
    lines += [f"Skipped {text}." for text in more["skipped"]]
    if hasattr(wording, "_ADJECTIVE"):
        with without_adjective_fix():
            before, _ = signals(source, settings)
        lines += difference("forecast filter fix", "before → after the adjective fix", before, now, judged, known, everything_)
    else:
        lines += ["", "forecast filter fix: this copy of the code does not have it, so it is not compared."]
    for name, note, change in VARIANTS:
        new, _ = signals(source, settings, change)
        lines += difference(name, note, now, new, judged, known, everything_)
    if judged:
        lines += ["", "A verdict is about one entity of one claim. A gained signal with another direction or metric than the one "
                      "judged needs a look by eye."]
    else:
        lines += ["", "Without --labels this shows what changes, not whether the change is right."]
    return lines + contents(source) + consumption(source)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare stored answers with the same answers after code took over some fields.")
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args(argv)
    path = args.db.expanduser()
    if not path.is_file():
        print(f"There is no database at {path}.")
        return 2
    labels = json.loads(args.labels.expanduser().read_text(encoding="utf-8")) if args.labels else None
    source = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
    source.execute("PRAGMA query_only = ON")
    try:
        print("\n".join(compare(source, view.cfg()["enrich"], labels, args.all)))
    finally:
        source.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
