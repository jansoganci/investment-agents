"""What today's code would make of the answers already stored: the checks, the keys and the event rules are run again in a
throwaway copy in memory. No model is asked and the database it reads is not written, so old evidence stays as it was.

Where a "same event?" question would be needed, the replay answers it from what was recorded then: two claims that were in one
event join again, any other pair stays apart. SEC is not asked either: company keys come from what was stored."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass
from types import SimpleNamespace

from shared import clock, sec
from shared import db as dbmod
from shared.radar import enrich, events, extract, impacts, report
from shared.radar.entities import Resolver

VERDICTS = ("accepted", "flagged", "rejected")


class _RecordedSec:
    """SEC's list as far as the stored keys tell it. Nothing is downloaded."""

    def __init__(self):
        self.known: dict[str, str] = {}

    def find(self, symbol: str) -> dict:
        if symbol not in self.known:
            raise sec.SecError("replay: SEC is not asked")
        return {"cik": self.known[symbol]}


def _copy(source, target, table: str, where: str = "1", args: tuple = ()) -> None:
    cursor = source.execute(f"SELECT * FROM {table} WHERE {where}", args)
    names = [d[0] for d in cursor.description]
    insert = f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})"
    target.executemany(insert, cursor.fetchall())


def _confirmed(rows: list[dict]) -> set[tuple]:
    """{(entity, metric, where it comes from, direction)} that these rows count: confirmed, not a hypothesis. A seen or
    reported movement and the pressure of each kind of driver stay apart."""
    return {(row["entity"], row["metric"], row["via"] or row["basis"], row["direction"]) for row in rows
            if row["status"] == "confirmed" and row["basis"] in impacts.COUNTED}


def _counts(conn, claims: dict, version: int) -> tuple[Counter, Counter]:
    """(events per counted direction, claims per counted direction)."""
    per_claim = Counter(k for claim in claims.values() for k in _confirmed(impacts.impacts([claim], version)))
    per_event = Counter()
    for members in events.memberships(conn).values():
        group = [claims[i] for i in members if i in claims]
        per_event.update(_confirmed(impacts.impacts(group, version)))
    return per_event, per_claim


def _count_lines(was: tuple, now: tuple) -> list[str]:
    lines = ["Confirmed directional counts, events (claims): the first rules on the stored claims → today's on the replayed."]
    keys = sorted(set(was[1]) | set(now[1]) | set(was[0]) | set(now[0]))
    for key in keys:
        lines.append(f"  {' · '.join(key)}: {was[0][key]} ({was[1][key]}) → {now[0][key]} ({now[1][key]})")
    total = [sum(c.values()) for c in (was[0], was[1], now[0], now[1])]
    lines.append(f"  total: {total[0]} ({total[1]}) → {total[2]} ({total[3]})")
    return lines


def _events_of(conn, claim_ids: set[int]) -> int:
    return sum(1 for members in events.memberships(conn).values() if claim_ids & set(members))


def _latest(source) -> list[int]:
    return [r[0] for r in source.execute("SELECT max(id) FROM radar_enrichments WHERE status = 'ok' GROUP BY article_id")]


def run(source, settings: dict) -> list[str]:
    """The report lines: stored against replayed. `source` is only read."""
    if not _latest(source):
        return ["Nothing to replay: no article has a stored answer."]
    target = sqlite3.connect(":memory:")
    try:
        return _lines(source, target, rebuild(source, target, settings))
    finally:
        target.close()


@dataclass
class Rebuilt:
    old: dict                   # stored claim id → stored claim
    before: dict                # replayed claim id → stored claim id
    skipped: list
    links: object               # events.Stats
    answers: int
    reused: int


def rebuild(source, target, settings: dict, *, vetoes: bool = True, worded: bool = True) -> Rebuilt:
    """Run today's code over the newest stored answer of every article into `target`, an empty database. `vetoes` and `worded`
    turn the frozen rules off for extract.v3 answers (evaluate.py measures what they are worth)."""
    dbmod.upgrade(target)
    latest = _latest(source)
    marks = ", ".join("?" * len(latest))
    _copy(source, target, "tags")
    _copy(source, target, "articles", f"id IN (SELECT article_id FROM radar_enrichments WHERE id IN ({marks}))", tuple(latest))
    _copy(source, target, "radar_enrichments", f"id IN ({marks})", tuple(latest))
    if source.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'radar_mappings'").fetchone():
        _copy(source, target, "radar_mappings")

    old = {c["id"]: c for c in report.claims(source, f"c.enrichment_id IN ({marks})", tuple(latest))}
    recorded = _RecordedSec()
    resolver = Resolver(target, recorded)
    for claim in old.values():
        for subject in claim["subjects"]:
            _, tag = resolver._company_tag(subject["name"]) if subject["key"].startswith("company:sec:") else (None, None)
            if tag and tag["maps_to"]:
                recorded.known[tag["maps_to"].strip().upper()] = subject["key"].rsplit(":", 1)[1]

    stamp = clock.utc_iso()
    before: dict[int, int] = {}                  # replayed claim id → stored claim id
    skipped = []
    for enrichment_id, article_id, digest, version, answer in target.execute(
            "SELECT id, article_id, input_hash, schema_version, answer FROM radar_enrichments ORDER BY article_id").fetchall():
        row = target.execute("SELECT id, title, full_text, published_at, created_at, tags, text_missing, companies "
                             "FROM articles WHERE id = ?", (article_id,)).fetchone()
        item = enrich.prepare(row, settings["max_input_chars"])
        read = extract.stored(answer, version)
        if item["hash"] != digest or read is None:
            why = "its text or the input limit changed since it was asked" if read else "its stored answer no longer reads"
            skipped.append(f"article {article_id}: {why}")
            continue
        enrich._store_claims(target, enrichment_id, item, read[0], read[1], resolver, stamp, vetoes=vetoes, worded=worded)
        ids = [r[0] for r in target.execute("SELECT id FROM radar_claims WHERE enrichment_id = ? ORDER BY id", (enrichment_id,))]
        were = sorted(i for i, c in old.items() if c["enrichment_id"] == enrichment_id)
        before.update(zip(ids, were))
    target.commit()

    was_in = {claim: event for event, members in events.memberships(source).items() for claim in members}
    reused = 0

    def relate(claim: dict, candidates: list) -> dict:
        nonlocal reused
        mine = was_in.get(before.get(claim["id"]))
        for number, (_, group) in enumerate(candidates, 1):
            if mine and any(was_in.get(before.get(other["id"])) == mine for other in group):
                reused += 1
                return {number: ("development", "replayed: they were in one event")}
        return {}

    links = events.assign(target, SimpleNamespace(id=None), None, settings, relate=relate)
    return Rebuilt(old, before, skipped, links, len(latest) - len(skipped), reused)


def _lines(source, target, built: Rebuilt) -> list[str]:
    old, before, links, skipped = built.old, built.before, built.links, built.skipped
    new = {before[c["id"]]: c for c in report.claims(target) if c["id"] in before}
    was = [old[i] for i in sorted(new)]
    count = lambda claims: " / ".join(str(sum(c["verdict"] == v for c in claims)) for v in VERDICTS)     # noqa: E731
    lines = [f"Replay of {built.answers} stored answer(s), {len(new)} claim(s). No model was asked; the database "
             "was only read.",
             f"Accepted / flagged / rejected: stored {count(was)} → now {count(new.values())}."]
    reasons = [Counter(r for c in claims for r in c["reasons"]) for claims in (was, new.values())]
    for name in sorted(set(reasons[0]) | set(reasons[1])):
        lines.append(f"  {name}: {reasons[0][name]} → {reasons[1][name]}")
    lines.append(f"Events over these claims: stored {_events_of(source, set(new))} → now "
                 f"{_events_of(target, {c['id'] for c in new.values()})}.")
    lines.append(f"  supporting statements {links.supported} · \"same event?\" questions the rules would ask {links.asked}, "
                 f"of them joined from a recorded link {built.reused}")
    replayed = {c["id"]: c for c in report.claims(target)}
    lines += _count_lines(_counts(source, {i: old[i] for i in new}, 1), _counts(target, replayed, impacts.RULES_VERSION))
    changed = [(i, old[i], new[i]) for i in sorted(new)
               if (old[i]["verdict"], old[i]["reasons"], _keys(old[i])) != (new[i]["verdict"], new[i]["reasons"], _keys(new[i]))]
    lines.append(f"Changed claims: {len(changed)}.")
    for number, a, b in changed:
        keys = "" if _keys(a) == _keys(b) else f" · {_keys(a)} → {_keys(b)}"
        lines.append(f"  article {a['article_id']} · claim {number}: {a['verdict']} ({', '.join(a['reasons']) or '-'}) → "
                     f"{b['verdict']} ({', '.join(b['reasons']) or '-'}){keys}")
    return lines + [f"Skipped {text}." for text in skipped]


def _keys(claim: dict) -> str:
    return json.dumps(sorted(s["key"] for s in claim["subjects"]), ensure_ascii=False)
