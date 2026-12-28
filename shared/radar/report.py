"""Reading what the enrichment stored. No model, no write."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta

from shared import clock
from shared.radar import events, impacts, mappings
from shared.radar.evidence import supported

CURRENT = events.CURRENT             # the current claims of an article: those of its newest answer


def claims(conn, where: str = "1", args: tuple = ()) -> list[dict]:
    cursor = conn.execute(
        "SELECT c.*, a.title AS article_title, a.url AS article_url, a.published_at, a.created_at AS article_saved "
        f"FROM radar_claims c JOIN articles a ON a.id = c.article_id WHERE {where} ORDER BY c.article_id, c.id", args)
    names = [d[0] for d in cursor.description]
    decided = mappings.decisions(conn)
    out = []
    for row in cursor:
        claim = dict(zip(names, row))
        claim["subjects"] = mappings.apply(json.loads(claim["subjects"]), decided)
        claim["reasons"] = json.loads(claim["reasons"])
        out.append(claim)
    return out


def _note(subject: dict, reasons: list) -> str:
    if subject.get("affects") == "unclear":
        return " (unresolved)"
    if not supported(subject, reasons):
        return " (not supported here)"
    if subject.get("counted") is False:
        return " (unlisted)" if subject.get("listed") is False else " (not counted)"
    if not impacts.own(subject):
        return " (exposed)" if subject["affects"] == "exposed" else " (only named)"
    return ""


def _who(claim: dict) -> str:
    return ", ".join(s["key"] + _note(s, claim["reasons"]) for s in claim["subjects"]) or "-"


def _claim_lines(claim: dict) -> list[str]:
    head = (f"  [{claim['id']}] {claim['verdict']}{' (' + ', '.join(claim['reasons']) + ')' if claim['reasons'] else ''} · "
            f"{claim['kind']} · {claim['attribution']}/{claim['state'] or '-'} · {claim['effect'] or '-'} · "
            f"{claim['metric'] or '-'} {claim['change'] or ''}".rstrip())
    lines = [head, f"      {_who(claim)}"]
    limits = impacts.scope(claim)
    if limits and claim.get("product_relation"):
        limits = f"{limits} ({claim['product_relation']})"
    if claim.get("measure") or limits:
        lines.append(f"      {claim.get('measure') or '-'} · {claim.get('movement') or '-'}" + (f" · {limits}" if limits else ""))
    return lines + [f"      \"{claim['quote'] or ''}\""]


def _impact_lines(rows: list[dict]) -> list[str]:
    """A commodity's price columns side by side (never one number), then every row by itself."""
    columns = []
    for entity, found in sorted(impacts.price_signals(rows).items()):
        cells = " | ".join(f"{name.replace('_', ' ')}: {found.get(name, '-')}" for name in impacts.SIGNALS)
        columns.append(f"  {entity} · price columns — {cells}")

    def how(r):
        return f"{r['basis']}: {r['via']}" if r["via"] else r["basis"]
    return columns + [f"  {r['entity']} · {r['metric']}: {r['direction']} ({how(r)}, {r['confidence']})"
                      + (f" [{r['scope']}]" if r.get("scope") else "")
                      + ("" if r["status"] == "confirmed" else f" · {r['status']}, not counted")
                      for r in sorted(rows, key=lambda r: r["status"] != "confirmed")]


def _event_lines(conn, event: str, ids: list[int], full: bool) -> list[str]:
    group = claims(conn, f"c.id IN ({', '.join('?' * len(ids))})", tuple(ids)) if ids else []
    first = conn.execute("SELECT a.title FROM radar_events e JOIN articles a ON a.id = e.first_article_id WHERE e.event_id = ?",
                         (event,)).fetchone()
    lines = [f"{event} · {first[0] if first else '?'} · {len({c['article_id'] for c in group})} article(s)"]
    if full:
        for claim in group:
            lines += _claim_lines(claim)
            lines.append(f"      {claim['article_url']}")
    return lines + _impact_lines(impacts.impacts(group))


def event(conn, event_id: str) -> list[str]:
    ids = events.memberships(conn).get(event_id)
    if ids is None:
        return [f"No event {event_id}."]
    return _event_lines(conn, event_id, ids, full=True)


def article(conn, article_id: int) -> list[str]:
    row = conn.execute("SELECT title, url FROM articles WHERE id = ?", (article_id,)).fetchone()
    if row is None:
        return [f"No article {article_id}."]
    lines = [f"Article {article_id} · {row[0]}", row[1]]
    for status, reason, model, kind, created in conn.execute(
            "SELECT status, reason, model, article_kind, created_at FROM radar_enrichments WHERE article_id = ? ORDER BY id",
            (article_id,)):
        lines.append(" · ".join(str(v) for v in (created, status, reason, model, kind) if v))
    for claim in claims(conn, f"c.article_id = ? AND {CURRENT}", (article_id,)):
        lines += _claim_lines(claim)
    return lines


def consumption(conn, since: str) -> list[str]:
    """What the calls used, per executor: the measure of quota use and throughput."""
    lines = []
    for name, model, asked, effort, calls, articles, quota, failed, tokens_in, cached, tokens_out, seconds in conn.execute(
            "SELECT executor, coalesce(model, requested_model) AS answered, requested_model, effort, count(*), sum(CASE WHEN outcome = 'ok' AND purpose = 'extract' THEN articles ELSE 0 END), "
            "sum(outcome = 'quota'), sum(outcome = 'failed'), sum(input_tokens), sum(cached_input_tokens), sum(output_tokens), "
            "sum(seconds) FROM radar_executor_calls WHERE created_at >= ? "
            "GROUP BY executor, answered, requested_model, effort ORDER BY executor, answered, effort", (since,)):
        who = f"{name}, {model}" + (f", effort {effort}" if effort else "") + (f", asked for {asked}" if model != asked else "")
        lines.append(f"Calls ({who}): {calls} · {articles} article(s) in answered calls · limit reached {quota} · failed {failed} · "
                     f"tokens in {tokens_in or 0} (cached {cached or 0}), out {tokens_out or 0} · {seconds / 60:.1f} min")
    return lines


def review(conn, everything: bool = False) -> list[str]:
    """The entity names that are still open over all current claims."""
    return mappings.review_lines(mappings.pending(claims(conn, CURRENT)), everything)


def period(conn, days: int, now: datetime | None = None) -> list[str]:
    since = clock.utc_iso((now or clock.now_utc()) - timedelta(days=days))
    states = Counter(dict(conn.execute("SELECT status, count(DISTINCT article_id) FROM radar_enrichments WHERE created_at >= ? "
                                       "GROUP BY status", (since,))))
    found = claims(conn, f"c.created_at >= ? AND {CURRENT}", (since,))
    verdicts = Counter(c["verdict"] for c in found)
    reasons = Counter(r for c in found for r in c["reasons"])
    lines = [f"Last {days} day(s): articles answered {states['ok']}, failed {states['failed']}, without text {states['not_attempted']}.",
             f"Claims: {len(found)} · accepted {verdicts['accepted']}, flagged {verdicts['flagged']}, rejected {verdicts['rejected']}."]
    if reasons:
        lines.append("Reasons: " + ", ".join(f"{name} {n}" for name, n in reasons.most_common()))
    lines += consumption(conn, since)
    lines += mappings.review_lines(mappings.pending(found))          # the one place names are put to me
    members = events.memberships(conn)
    recent = {event for event, in conn.execute("SELECT DISTINCT event_id FROM radar_event_claims WHERE created_at >= ?", (since,))}
    lines.append(f"Events with something new: {len(recent & set(members))}.")
    for event_id in sorted(recent & set(members), key=lambda e: (-len(members[e]), e)):
        lines.append("")
        lines += _event_lines(conn, event_id, members[event_id], full=False)
    return lines
