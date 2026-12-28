"""The `radar.v2` records of the window, from a snapshot. Pure: the same snapshot gives the same records, so an unchanged one is
never sent again. No record holds the time it was built.

Two kinds of record:
    event       one real-world development: its articles, entities, claim references and signals
    analysis    one article: whether and when it was analysed, and what belongs to no event (a price that only moved)

A claim belongs to exactly one of the two, so adding signals up over both never counts a claim twice."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from shared import clock
from shared.radar import aliases, extract, impacts
from shared.radar.evidence import supported
from shared.radar.export_v2 import contract
from shared.radar.export_v2.model import Snapshot
from shared.radar.export_v2.rules import Rules, signal

EVENT_KINDS = ("driver", "statement")                  # as events.py: only these wait for an event
MEMBER_RANK = {"first": 3, "development": 2, "same_report": 1}
_EVIDENCE_RANK = {"quote": 3, "context": 2, "topic": 1, "unchecked": 0}
_RANK = {"low": 0, "medium": 1, "high": 2}


@dataclass
class Projection:
    window: dict                 # {"days", "from", "to"}
    events: dict                 # event id → record
    analyses: dict               # article id → record
    health: dict
    known: dict                  # ("event"|"analysis", key) → newest window day, for EVERY one the database knows


def _clean(value, allowed: tuple) -> str | None:
    return value if value in allowed else None


def _cut(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _exportable(claim: dict) -> bool:
    """What the impact rules may use: not rejected, not an opinion, and of a kind and attribution the contract knows."""
    return (claim["verdict"] in contract.VERDICTS and claim["kind"] in contract.CLAIM_KINDS
            and claim["attribution"] in contract.ATTRIBUTIONS)


def _ref(claim: dict, article_id: str) -> dict:
    return {"claim": claim["id"], "article_id": article_id, "kind": claim["kind"], "attribution": claim["attribution"],
            "state": _clean(claim.get("state"), contract.STATES), "reading": _clean(claim.get("reading"), contract.READINGS),
            "effect": _clean(claim.get("effect"), contract.EFFECTS), "cause": _clean(claim.get("cause"), contract.CAUSES),
            "metric": _clean(claim.get("metric"), contract.METRICS), "change": _clean(claim.get("change"), contract.CHANGES),
            "happened_on": _day_or_none(claim.get("happened_on")), "verdict": claim["verdict"],
            "flags": sorted({*_scope_flags(claim), *(r for r in claim.get("reasons") or ()
                                                     if contract.FLAG.fullmatch(str(r)))})[: contract.MAX_FLAGS]}


def _scope_flags(claim: dict) -> list[str]:
    """What the measure is limited to, as codes in `flags`: a reader needs it to keep two markets or a grade apart. Only fixed
    words leave; a market that is not in the region table is just "other"."""
    out = []
    if claim.get("product"):
        relation = claim.get("product_relation")
        out.append(f"scope_{relation if relation in extract.PRODUCT_RELATIONS else 'subtype'}")
    if place := impacts.market(claim):
        known = place.replace(" ", "_")
        flag = f"scope_market_{known}"
        out.append(flag if place in aliases.REGIONS and contract.FLAG.fullmatch(flag) else "scope_market_other")
    if (compared := claim.get("compared_to")) in extract.COMPARED_TO and compared != "other":
        out.append(f"scope_vs_{compared}")
    return out


def _day_or_none(value) -> str | None:
    try:
        return value if value and date.fromisoformat(value).isoformat() == value else None
    except (ValueError, TypeError):
        return None


def validated(subject: dict, reasons) -> bool:
    """May this entity leave? Supported by its claim, settled enough to be counted, and a key of a known kind."""
    key = subject.get("key") or ""
    return (subject.get("type") in contract.ENTITY_TYPES and subject.get("role") in contract.ROLES
            and supported(subject, reasons) and subject.get("counted") is not False
            and key.startswith(subject["type"] + ":") and len(key) <= contract.MAX_KEY
            and contract.ENTITY_KEY.fullmatch(key) is not None)


def _entities(claims: list[dict]) -> list[dict]:
    """One row per (key, role), with the strongest evidence any claim gives it."""
    found: dict = {}
    for claim in claims:
        for subject in claim["subjects"]:
            if not validated(subject, claim.get("reasons")):
                continue
            key = subject["key"]
            name = key.split(":", 1)[1] if subject["type"] == "commodity" else subject.get("name") or key.split(":", 1)[1]
            evidence = subject.get("evidence") if subject.get("evidence") in contract.EVIDENCE else "unchecked"
            row = {"type": subject["type"], "key": key, "label": _cut(name, contract.MAX_LABEL), "role": subject["role"],
                   "evidence": evidence}
            old = found.get((key, row["role"]))
            if old is None or (-_EVIDENCE_RANK[evidence], row["label"]) < (-_EVIDENCE_RANK[old["evidence"]], old["label"]):
                found[(key, row["role"])] = row
    return [found[k] for k in sorted(found)]


def _signals(claims: list[dict], entities: list[dict], rules: Rules) -> list[dict]:
    """The rows of the impact rules over these claims, for validated entities only; counted ones first."""
    keys = {e["key"] for e in entities}
    out = []
    for row in rules.rows(claims):
        if contract.subject_of(row["entity"]) not in keys:
            continue
        if found := signal(row):
            out.append(found)
    return sorted(out, key=lambda s: (not s["counted"], s["entity"], s["family"], s["metric"], s["basis"], s["status"],
                                      s["via"] or "", s["claims"]))


def _capped(refs: list[dict], entities: list[dict], signals: list[dict]) -> tuple[list, list, list, bool]:
    """The record's lists within the contract's limits, still closed over themselves: a signal stays only if its entity (for a
    group, the commodity) is still listed, keeps only the claims still listed, and goes when none is left."""
    cut = len(refs) > contract.MAX_CLAIMS or len(entities) > contract.MAX_ENTITIES
    refs, entities = refs[: contract.MAX_CLAIMS], entities[: contract.MAX_ENTITIES]
    claims, keys = {r["claim"] for r in refs}, {e["key"] for e in entities}
    signals = [{**s, "claims": [c for c in s["claims"] if c in claims]} for s in signals
               if contract.subject_of(s["entity"]) in keys]
    signals = [s for s in signals if s["claims"]]
    return refs, entities, signals[: contract.MAX_SIGNALS], cut or len(signals) > contract.MAX_SIGNALS


def _linked(links: list[dict], refs: list[dict]) -> list[dict]:
    """The articles of an event within the limit. Those of the listed claims come first, so none of them is cut: there are never
    more claims than places."""
    if len(links) <= contract.MAX_LINKS:
        return links
    needed = {r["article_id"] for r in refs}
    return sorted(links, key=lambda a: (a["article_id"] not in needed, a["relation"] != "first"))[: contract.MAX_LINKS]


def _members(snapshot: Snapshot) -> tuple[dict, dict]:
    """(event id → {claim id: its newest link row}, event id → claim ids that only relate to it). As events.memberships: a
    'related' row only links; otherwise the newest row of (event, claim) counts and 'removed' takes the claim out."""
    newest: dict = {}
    related: dict = {}
    for link in snapshot.links:
        if link.relation == "related":
            related.setdefault(link.event_id, set()).add(link.claim_id)
        else:
            newest[(link.event_id, link.claim_id)] = link
    members: dict = {}
    for (event, claim), link in newest.items():
        if link.relation in MEMBER_RANK:
            members.setdefault(event, {})[claim] = link
    return members, related


def build(snapshot: Snapshot, window_days: int, now: datetime | None = None, rules: Rules | None = None) -> Projection:
    rules = rules or Rules()
    to_day = clock.today_local(now)
    from_day = (date.fromisoformat(to_day) - timedelta(days=window_days - 1)).isoformat()
    articles = snapshot.articles
    inside = {number for number, article in articles.items() if article.day >= from_day}
    claims = {c["id"]: c for c in snapshot.claims if c["article"] in inside}
    members, related = _members(snapshot)

    # --- events ----------------------------------------------------------------------------------------------------------
    usable = {event: [claims[i] for i in sorted(ids) if i in claims and _exportable(claims[i])]
              for event, ids in members.items() if event in snapshot.events}
    usable = {event: group for event, group in usable.items() if group}
    event_of: dict = {}                                    # claim id → the event that carries it (one, the first by id)
    for event in sorted(usable):
        usable[event] = [c for c in usable[event] if c["id"] not in event_of]
        for claim in usable[event]:
            event_of[claim["id"]] = event
    usable = {event: group for event, group in usable.items() if group}

    near: dict = {}                                        # event → related events, both ways
    for event, ids in related.items():
        for claim in ids:
            other = event_of.get(claim)
            if event in usable and other and other != event:
                near.setdefault(event, set()).add(other)
                near.setdefault(other, set()).add(event)

    analysed_at = {number: next((a.created_at for a in reversed(rows) if a.status == "ok"), None)
                   for number, rows in snapshot.attempts.items()}

    events: dict = {}
    unlisted: set = set()                                  # articles that an event's cut list has no place for
    for event, group in usable.items():
        numbers = sorted({c["article"] for c in group})
        links: dict = {}
        for claim in group:
            row = members[event][claim["id"]]
            old = links.get(claim["article"])
            if old is None or MEMBER_RANK[row.relation] > MEMBER_RANK[old.relation]:
                links[claim["article"]] = row
        listed = [{"article_id": articles[n].id, "relation": links[n].relation,
                   "decided_by": _clean(links[n].decided_by, contract.DECIDERS) or "code"} for n in numbers]
        for claim in sorted(related.get(event, ())):       # an article that only relates to it
            if claim in claims and claims[claim]["article"] not in links:
                number = claims[claim]["article"]
                links[number] = None
                listed.append({"article_id": articles[number].id, "relation": "related", "decided_by": "model"})
        entities = _entities(group)
        refs = [_ref(c, articles[c["article"]].id) for c in group]
        refs, entities, signals, cut = _capped(refs, entities, _signals(group, entities, rules))
        shown = _linked(listed, refs)
        unlisted |= {a["article_id"] for a in listed} - {a["article_id"] for a in shown}
        others = sorted(near.get(event, ()))
        # the signal and claim counts are of what is listed; articles and sources are of the whole event
        doubt = {"articles": len(numbers), "sources": len({articles[n].source for n in numbers}),
                 "counted_signals": sum(s["counted"] for s in signals),
                 "uncounted_signals": sum(not s["counted"] for s in signals),
                 "flagged_claims": sum(r["verdict"] == "flagged" for r in refs),
                 "truncated": cut or len(shown) < len(listed) or len(others) > contract.MAX_RELATED}
        weighed = [s for s in signals if s["counted"]] or signals
        first = snapshot.events[event]
        days = [articles[n].day for n in numbers]
        stamps = [analysed_at.get(n) for n in numbers if analysed_at.get(n)]
        events[event] = {
            "id": event, "day": max(days), "first_day": min(days),
            "first_article_id": articles[first].id if first in inside else None,
            "confidence": max((s["confidence"] for s in weighed), key=_RANK.__getitem__, default="low"),
            "uncertainty": doubt, "articles": shown,
            "related": others[: contract.MAX_RELATED], "entities": entities, "claims": refs,
            "signals": signals, "rules_version": rules.version, "analyzed_at": max(stamps, default=None)}

    # --- one record an article that was taken up -----------------------------------------------------------------------
    by_article: dict = {}
    for claim in claims.values():
        by_article.setdefault(claim["article"], []).append(claim)
    linked: dict = {}
    for event, record in events.items():
        for link in record["articles"]:
            linked.setdefault(link["article_id"], set()).add(event)
    placed = {claim for ids in members.values() for claim in ids}

    analyses: dict = {}
    states: Counter = Counter()
    for number in sorted(inside):
        rows = snapshot.attempts.get(number, [])
        article = articles[number]
        if not rows and number not in snapshot.queued:
            states["not_analyzed"] += 1
            continue
        mine = sorted(by_article.get(number, []), key=lambda c: c["id"])
        ok = next((a for a in reversed(rows) if a.status == "ok"), None)
        newest = rows[-1] if rows else None
        if ok:
            waits = any(_exportable(c) and c["kind"] in EVENT_KINDS and not c.get("bare") and c["id"] not in placed for c in mine)
            status = "waiting_link" if waits else "analyzed"
        elif any(a.status == "not_attempted" for a in rows):
            status = "no_text"
        else:
            status = "failed" if newest and newest.status == "failed" else "pending"
        states[status] += 1
        loose = [c for c in mine if _exportable(c) and c["id"] not in event_of]
        entities = _entities([c for c in mine if c["verdict"] != "rejected"])
        signals = _signals(loose, _entities(loose), rules)
        refs, entities, signals, cut = _capped([_ref(c, article.id) for c in loose], entities, signals)
        inside_events = sorted(linked.get(article.id, ()))
        verdicts = Counter(c["verdict"] for c in mine)
        analyses[article.id] = {
            "article_id": article.id, "day": article.day, "status": status,
            "stale": bool(ok) and (newest.input_hash != ok.input_hash or newest.prompt_version != ok.prompt_version),
            "analyzed_at": ok.created_at if ok else None, "attempted_at": newest.created_at if newest else None,
            "article_kind": _clean(ok.article_kind, contract.ARTICLE_KINDS) if ok else None,
            "prompt_version": ok.prompt_version if ok else None, "schema_version": ok.schema_version if ok else None,
            "counts": {name: verdicts[name] for name in contract.COUNT_FIELDS},
            "events": inside_events[: contract.MAX_EVENTS], "entities": entities, "claims": refs, "signals": signals,
            "truncated": cut or article.id in unlisted or len(inside_events) > contract.MAX_EVENTS}

    newest_ok = max((r for r in analyses.values() if r["analyzed_at"]), key=lambda r: r["analyzed_at"], default=None)
    health = {"last_analyzed_at": newest_ok["analyzed_at"] if newest_ok else None,
              **{name: states[name] for name in ("analyzed", "waiting_link", "failed", "no_text", "pending", "not_analyzed")},
              "paused_until": snapshot.paused_until, "rules_version": rules.version,
              "prompt_version": newest_ok["prompt_version"] if newest_ok else None,
              "schema_version": newest_ok["schema_version"] if newest_ok else None}

    known = {("analysis", article.id): article.day for article in articles.values()}
    for event, first in snapshot.events.items():
        numbers = snapshot.event_articles.get(event, set()) | {first}
        known[("event", event)] = max((articles[n].day for n in numbers if n in articles), default=None)

    for record in events.values():
        contract.check_event(record)
    for record in analyses.values():
        contract.check_analysis(record)
    window = {"days": window_days, "from": from_day, "to": to_day}
    return Projection(window, events, analyses, health, known)
