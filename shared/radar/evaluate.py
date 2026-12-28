"""Stored claims against my own labels: the measures that decide whether the enrichment is good enough. No model is asked.

The labels file is kept in the data folder, never in git:

    {"articles": {"<article id>": {"article_kind": "driver",
                                   "claims": [{"quote": "a passage of the post", "effect": "supply_down", "event": "A"}]}}}

A labelled claim is matched to a stored one of the same article when one passage holds the other. `event` is any name: labelled
claims with the same name belong to one development."""

from __future__ import annotations

from datetime import datetime, timedelta
from itertools import combinations

from shared import clock
from shared.radar import checks, events, impacts, report

MARKS = {          # name: (pass mark, "max" or "min")
    "rejected_share": (0.10, "max"), "effect_correct": (0.85, "min"), "direction_opposite": (0.03, "max"),
    "price_only_precision": (0.90, "min"), "price_only_recall": (0.90, "min"), "false_merge": (0.02, "max"),
    "missed_link": (0.20, "max"), "companies_not_named": (0, "max"), "monthly_usd": (9.0, "max"),
}


def _share(part: int, whole: int) -> float | None:
    return part / whole if whole else None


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


def measure(conn, labels: dict, now: datetime | None = None) -> dict:
    """measure name → value, or None when the labels say nothing about it."""
    now = now or clock.now_utc()
    produced = rejected = not_named = 0
    effects = right = opposite = 0
    said = truly = both = 0                    # price_only
    matched: list[tuple[int, str]] = []        # (stored claim id, label event name)
    for key, label in (labels.get("articles") or {}).items():
        article_id = int(key)
        row = conn.execute("SELECT article_kind FROM radar_enrichments WHERE article_id = ? AND status = 'ok' "
                           "ORDER BY id DESC LIMIT 1", (article_id,)).fetchone()
        if row is None:
            continue
        stored = report.claims(conn, f"c.article_id = ? AND {report.CURRENT}", (article_id,))
        produced += len(stored)
        rejected += sum(c["verdict"] == "rejected" for c in stored)
        not_named += sum("company_not_named" in c["reasons"] for c in stored)
        if label.get("article_kind"):
            said += row[0] == "price_only"
            truly += label["article_kind"] == "price_only"
            both += row[0] == "price_only" and label["article_kind"] == "price_only"
        usable = [c for c in stored if c["verdict"] != "rejected"]
        for item in label.get("claims") or []:
            claim = _match(item, usable)
            if item.get("effect"):
                effects += 1
                got = claim["effect"] if claim else None
                right += got == item["effect"]
                a, b = impacts.PRESSURE.get(item["effect"]), impacts.PRESSURE.get(got)
                opposite += bool(a and b and a != b)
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
    return {
        "rejected_share": _share(rejected, produced), "effect_correct": _share(right, effects),
        "direction_opposite": _share(opposite, effects), "price_only_precision": _share(both, said),
        "price_only_recall": _share(both, truly), "false_merge": _share(wrong, merged), "missed_link": _share(missed, linked),
        "companies_not_named": not_named if produced else None, "monthly_usd": _monthly_cost(conn, now),
    }


def lines(values: dict) -> list[str]:
    out = []
    for name, (mark, kind) in MARKS.items():
        value = values.get(name)
        if value is None:
            out.append(f"{name}: not measured")
            continue
        passed = value <= mark if kind == "max" else value >= mark
        shown = f"{value:.2f}" if isinstance(value, float) else str(value)
        out.append(f"{name}: {shown} ({'pass' if passed else 'FAIL'}, {kind} {mark})")
    return out
