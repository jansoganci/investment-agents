"""Made-up enrichment rows, written straight into the engine's tables (no real post text is kept in git). Every text the
engine stores and the cloud must never see carries SECRET, so one search finds a leak."""

import json
from pathlib import Path

from shared import config
from tests.radar.helpers import article

SECRET = "SECRET"
ROOT = Path(__file__).resolve().parents[3]
WORKER = ROOT / "cloud" / "radar-ingest"
FIXTURES = Path(__file__).with_name("fixtures")


def enrich_settings(monkeypatch, **values):
    """The `radar.enrich_sync` block of settings.yaml with these values changed."""
    real = config.settings

    def patched():
        data = real()
        radar = {**data["radar"], "enrich_sync": {**data["radar"]["enrich_sync"], **values}}
        return {**data, "radar": radar}
    monkeypatch.setattr(config, "settings", patched)


def post(db, n, day=26, month=12, **kwargs):
    """Article number n (its local id), published on that day."""
    article(db, n, published=f"2026-{month:02d}-{day:02d}T09:00:00Z", created=f"2026-{month:02d}-{day:02d}T10:00:00Z", **kwargs)
    return db.execute("SELECT max(id) FROM articles").fetchone()[0]


def subject(key, role="subject", evidence="quote", **extra):
    kind, name = key.split(":", 1)
    return {"type": kind, "name": name.split(":")[-1], "role": role, "key": key, "slug": name, "verified_by": "none",
            "counted": True, "evidence": evidence, "mention": f"{SECRET}-MENTION", "context_quote": f"{SECRET}-CONTEXT", **extra}


def claim(**changes):
    base = {"kind": "driver", "attribution": "fact", "state": "happened", "effect": "supply_down", "cause": "disruption",
            "metric": "supply_volume", "change": "down", "subjects": [subject("commodity:copper")],
            "source_name": "Kurgu Madencilik", "source_class": "primary", "quote": f"{SECRET}-QUOTE", "quote_start": 0,
            "value_text": f"{SECRET}-VALUE", "anchor": f"{SECRET}-ANCHOR", "period_text": f"{SECRET}-PERIOD",
            "country": "Chile", "happened_on": None, "verdict": "accepted", "reasons": []}
    return {**base, **changes}


def enrichment(db, article_id, *claims, status="ok", at="2026-12-27T08:00:00Z", digest="hash-1", prompt=2, schema=2,
               kind="driver"):
    """One processing row and, for an answer, its claims. Returns the claim ids."""
    row = db.execute(
        "INSERT INTO radar_enrichments (article_id, input_hash, prompt_version, schema_version, status, article_kind, answer, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (article_id, digest, prompt, schema, status, kind if status == "ok" else None, f"{SECRET}-ANSWER", at)).lastrowid
    ids = []
    for number, item in enumerate(claims, 1):
        item = {**item, "subjects": json.dumps(item["subjects"]), "reasons": json.dumps(item["reasons"]),
                "ref": f"c{number}", "enrichment_id": row, "article_id": article_id, "created_at": at}
        ids.append(db.execute(f"INSERT INTO radar_claims ({', '.join(item)}) VALUES ({', '.join('?' * len(item))})",
                              tuple(item.values())).lastrowid)
    db.commit()
    return ids


def link(db, event, claim_id, relation="same_report", decided_by="code", at="2026-12-27T08:00:00Z"):
    db.execute("INSERT INTO radar_event_claims (event_id, claim_id, relation, decided_by, created_at) VALUES (?, ?, ?, ?, ?)",
               (event, claim_id, relation, decided_by, at))
    db.commit()


def event(db, number, article_id, *claim_ids, at="2026-12-27T08:00:00Z"):
    """A new event holding these claims, the first as 'first'."""
    event_id = f"ev_{number:020x}"
    db.execute("INSERT INTO radar_events (event_id, first_article_id, created_at) VALUES (?, ?, ?)", (event_id, article_id, at))
    for n, claim_id in enumerate(claim_ids):
        link(db, event_id, claim_id, "first" if n == 0 else "same_report", at=at)
    return event_id
