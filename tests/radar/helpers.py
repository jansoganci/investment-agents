"""Made-up posts for the Radar tests (no real post text is kept in git)."""

import json
from datetime import datetime, timezone

from shared import config

NOW = datetime(2026, 12, 27, 18, 0, tzinfo=timezone.utc)          # 21:00 in Istanbul
SECRET_BODY = "SECRET-ARTICLE-BODY"


def article(conn, n, *, sentence="Copper output rose 3.6% in Chile.", published="2026-12-26T09:00:00Z", created="2026-12-26T10:00:00Z",
            tags=(), companies=(), cut=False, url=None, title=None, site="emtia", body=SECRET_BODY):
    url = url or f"https://www.emtiadefteri.com/yazi-{n}/"
    conn.execute(
        "INSERT INTO articles (url, site, title, published_at, tags, companies, sentence, full_text, text_missing, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (url, site, title or f"Başlık {n}", published, json.dumps(list(tags), ensure_ascii=False),
         json.dumps(list(companies), ensure_ascii=False), None if cut else sentence, body, int(cut), created))
    conn.commit()
    return url


def tag(conn, name, kind, maps_to=None, us=None, status="confirmed"):
    conn.execute("INSERT INTO tags (tag, kind, maps_to, us_listed, status, source, created_at) VALUES (?, ?, ?, ?, ?, 'ai', 'x')",
                 (name, kind, maps_to, us, status))
    conn.commit()


def radar_settings(monkeypatch, *, window_days=None, records_per_batch=None, monthly_max_usd=None, enrich=None, **translation):
    """The `radar` block of settings.yaml with these values changed."""
    real = config.settings

    def patched():
        data = real()
        radar = dict(data["radar"])
        if window_days is not None:
            radar["window_days"] = window_days
        if records_per_batch is not None:
            radar["batch_size"] = records_per_batch
        radar["translation"] = {**radar["translation"], **translation}
        if monthly_max_usd is not None:
            radar["ai"] = {**radar["ai"], "monthly_max_usd": monthly_max_usd}
        if enrich is not None:
            radar["enrich"] = {**radar["enrich"], **enrich}
        return {**data, "radar": radar}
    monkeypatch.setattr(config, "settings", patched)


def turkish(job, system, prompt):
    """The stand-in model: the same numbers, marked as Turkish."""
    return {key: f"TR {text}" for key, text in json.loads(prompt).items()}
