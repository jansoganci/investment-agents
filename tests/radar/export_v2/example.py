"""The frontend's example: a made-up window as `radar.v2` sends it. It is built by the real projection, with impact rows
written out by hand (rules version 3's shape), so that every column appears and no engine version changes it.

    uv run python -m tests.radar.export_v2.example        # rewrites fixtures/consumer_example.json"""

import json
from datetime import datetime, timezone
from pathlib import Path

from shared.radar.export_v2 import contract, delta, project
from shared.radar.export_v2.model import Article, Attempt, Link, Snapshot
from shared.radar.export_v2.rules import Rules

PATH = Path(__file__).with_name("fixtures") / "consumer_example.json"
NOW = datetime(2026, 12, 27, 18, 0, tzinfo=timezone.utc)
COPPER, COMPANY = "commodity:copper", "company:name:kurgu-madencilik"


def _id(n):
    return f"{n:064x}"


def _subject(key, evidence="quote", role="subject"):
    return {"type": key.split(":")[0], "name": "Kurgu Madencilik" if key == COMPANY else "copper", "key": key, "role": role,
            "counted": True, "evidence": evidence}


def _claim(n, article, **changes):
    base = {"id": n, "article": article, "kind": "driver", "attribution": "fact", "state": "happened", "reading": "stated",
            "effect": "supply_down", "cause": "disruption", "metric": "supply_volume", "change": "down", "happened_on": None,
            "verdict": "accepted", "reasons": [], "subjects": [_subject(COPPER)], "source_name": True,
            "source_class": "primary", "article_kind": "driver", "bare": False}
    return {**base, **changes}


CLAIMS = [
    _claim(1, 1, happened_on="2026-12-26", subjects=[_subject(COPPER), _subject(COMPANY, "context", "direct")]),
    _claim(2, 1, kind="statement", attribution="forecast", state="forecast", effect="none", cause=None, metric="price",
           change="up", source_class="secondary"),
    _claim(3, 2),
    _claim(4, 2, effect="inventory_down", metric="inventory"),
    _claim(5, 2, effect="demand_up", metric="demand_volume", change="up", state="planned", cause="capacity"),
    _claim(6, 3, kind="observation", effect="none", cause=None, metric="price", change="down", article_kind="price_only"),
    _claim(7, 5, effect="supply_up", change="up", cause="capacity", verdict="flagged", reasons=["input_cut"]),
]


def _row(entity, metric, direction, basis, via, status, confidence, *claims):
    return {"entity": entity, "metric": metric, "direction": direction, "basis": basis, "via": via, "status": status,
            "confidence": confidence, "claim_ids": set(claims)}


ROWS = [
    _row(COPPER, "price", "positive", "rule", "supply", "confirmed", "high", 1, 3),
    _row(COPPER, "supply_volume", "negative", "reported", None, "confirmed", "high", 1, 3),
    _row(COMPANY, "supply_volume", "negative", "reported", None, "confirmed", "high", 1),
    _row("group:producers:copper", "selling_price", "positive", "hypothesis", "supply", "hypothesis", "low", 1, 3),
    _row("group:users:copper", "input_cost", "negative", "hypothesis", "supply", "hypothesis", "low", 1, 3),
    _row(COPPER, "price", "positive", "reported", None, "forecast", "low", 2),
    _row(COPPER, "price", "positive", "rule", "inventory", "confirmed", "high", 4),
    _row(COPPER, "price", "positive", "rule", "demand", "planned", "medium", 5),
    _row(COPPER, "price", "negative", "observed", None, "confirmed", "high", 6),
]


def _rules(claims):
    held = {c["id"] for c in claims}
    return [{**row, "claim_ids": sorted(row["claim_ids"] & held)} for row in ROWS if row["claim_ids"] <= held]


def snapshot() -> Snapshot:
    articles = {n: Article(_id(n), day, "emtia") for n, day in
                ((1, "2026-12-26"), (2, "2026-12-27"), (3, "2026-12-27"), (4, "2026-12-27"), (5, "2026-12-27"))}

    def ok(at, kind="driver"):
        return [Attempt("ok", "h1", 3, 3, at, kind)]
    attempts = {1: ok("2026-12-26T11:00:00Z"), 2: ok("2026-12-27T11:00:00Z"), 3: ok("2026-12-27T11:01:00Z", "price_only"),
                4: [Attempt("failed", "h1", 3, 3, "2026-12-27T11:02:00Z")], 5: ok("2026-12-27T11:03:00Z")}
    events = {f"ev_{1:020x}": 1, f"ev_{2:020x}": 1}
    one, two = events
    links = [Link(one, 1, "first", "code"), Link(one, 3, "development", "model"), Link(one, 4, "same_report", "model"),
             Link(one, 5, "same_report", "model"), Link(two, 2, "first", "code"), Link(one, 2, "related", "model")]
    return Snapshot(articles, attempts, CLAIMS, links, events, {one: {1, 2}, two: {1}})


def build() -> dict:
    """{"batches": […], "commit": {…}} of a first sync of the made-up window."""
    current = project.build(snapshot(), 90, NOW, Rules(_rules, 3))
    batches = delta.plan(current, {}, NOW, batch_size=5, max_bytes=200_000)
    commit = {"contract": contract.SYNC_VERSION, "sync_id": "2026-12-27T18:00:00Z", "complete": True,
              "window": current.window, "batches": len(batches), "records": sum(len(b.entries) for b in batches),
              "health": current.health}
    contract.check_commit(commit)
    return {"batches": [b.doc for b in batches], "commit": commit}


if __name__ == "__main__":
    PATH.write_text(json.dumps(build(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Written {PATH}")
