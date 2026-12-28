import json
import sqlite3

import pytest

from agents.counter.count import _entity
from agents.eye import scanlog
from shared.radar import changes, contract, view
from tests.radar.helpers import NOW, SECRET_BODY, article, radar_settings, tag


def records(now=NOW):
    conn = view.connect()
    try:
        return view.build(conn, now)
    finally:
        conn.close()


def one(now=NOW):
    (item,) = records(now).items.values()
    return item


def test_the_default_settings_keep_the_ai_off_and_90_days():
    assert view.cfg()["window_days"] == 90
    assert view.cfg()["translation"]["enabled"] is False
    assert view.cfg()["batch_size"] == 5 and view.cfg()["sync"]["enabled"] is True
    assert view.cfg()["enrich"]["enabled"] is False


@pytest.mark.parametrize("sql", ["SELECT full_text FROM articles", "SELECT * FROM holdings", "SELECT in_portfolio FROM stocks",
                                 "SELECT * FROM other_assets", "SELECT * FROM card_entries", "SELECT * FROM snapshots",
                                 "SELECT error FROM runs", "SELECT text FROM bulletins",
                                 "UPDATE articles SET title = 'x'"])
def test_the_view_connection_cannot_read_bodies_or_the_portfolio(db, sql):
    conn = view.connect()
    try:
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(sql).fetchall()
    finally:
        conn.close()


def test_no_body_and_no_holding_reaches_a_batch(db):
    article(db, 1, tags=("Coca-Cola",))
    tag(db, "Coca-Cola", "company", "KO", 1)
    db.execute("INSERT INTO stocks (id, ticker, company, status, in_portfolio, created_at) VALUES (1, 'KO', 'SECRET-HOLDING', 'watching', 'yes', 'x')")
    db.execute("INSERT INTO holdings (kind, stock_id, date, quantity, price, created_at) VALUES ('buy', 1, '2026-10-04', 12345, 85.65, 'x')")
    db.commit()
    text = json.dumps([b.doc for b in changes.plan(db, records(), "local", NOW)], ensure_ascii=False)
    assert "KO" in text
    for secret in (SECRET_BODY, "SECRET-HOLDING", "12345", "85.65", "in_portfolio", "full_text"):
        assert secret not in text


def test_an_item_carries_the_contract_fields_and_a_stable_id(db):
    url = article(db, 1, url="https://www.emtiadefteri.com/bakir-uretimi/?ref=mail#top", tags=("Bakır",))
    item = one()
    assert tuple(item) == contract.ITEM_FIELDS
    assert item["id"] == scanlog.url_key(url)
    assert item["url"] == "https://www.emtiadefteri.com/bakir-uretimi/"
    assert (item["day"], item["published_at"], item["first_seen_at"]) == ("2026-12-26", "2026-12-26T09:00:00Z", "2026-12-26T10:00:00Z")
    assert (item["text_status"], item["summary_status"], item["summary_tr"], item["tags"]) == ("full", "pending", None, ["Bakır"])


def test_a_space_or_a_turkish_letter_in_an_address_is_encoded(db):
    article(db, 1, url="https://www.emtiadefteri.com/bakır fiyatı/")
    item = one()
    assert item["url"] == "https://www.emtiadefteri.com/bak%C4%B1r%20fiyat%C4%B1/"
    contract.check_item(item)


def test_the_day_is_the_istanbul_day(db):
    article(db, 1, published="2026-12-25T22:30:00Z")
    assert one()["day"] == "2026-12-26"


@pytest.mark.parametrize("published", [None, "", "3 days ago"])
def test_an_unknown_publication_date_stays_unknown(db, published):
    article(db, 1, published=published)
    current = records()
    (item,) = current.items.values()
    assert item["day"] is None and item["published_at"] is None
    assert current.days["unknown"]["items"] == 1 and set(current.days) == {"unknown"}


def test_the_window_is_90_istanbul_days_and_the_database_keeps_the_rest(db):
    article(db, 1, published="2026-09-29T09:00:00Z")          # day 90: still in
    article(db, 2, published="2026-09-28T09:00:00Z")          # day 91: out
    article(db, 3, published="2025-01-01T09:00:00Z")          # saved yesterday, published long ago: out
    current = records()
    assert current.window == {"days": 90, "from": "2026-09-29", "to": "2026-12-27"}
    assert [i["day"] for i in current.items.values()] == ["2026-09-29"]
    assert db.execute("SELECT count(*) FROM articles").fetchone() == (3,)


def test_the_window_length_is_a_setting(db, monkeypatch):
    radar_settings(monkeypatch, window_days=1)
    article(db, 1, published="2026-12-26T09:00:00Z")
    article(db, 2, published="2026-12-27T09:00:00Z")
    assert [i["day"] for i in records().items.values()] == ["2026-12-27"]


def test_summary_and_text_status(db):
    article(db, 1, cut=True)
    article(db, 2, sentence="")
    article(db, 3, sentence=None)
    by_url = {i["url"][-2]: i for i in records().items.values()}
    assert (by_url["1"]["text_status"], by_url["1"]["summary_status"], by_url["1"]["summary_en"]) == ("cut", "none", None)
    assert [by_url[k]["summary_status"] for k in "23"] == ["none", "none"]


def test_entities_come_from_confirmed_tags_and_companies_once_each(db):
    article(db, 1, tags=("Bakır", "Copper", "Enerji", "Asya", "Bekleyen", "Bilinmeyen"), companies=("BHP", "BHP Group", "Codelco"))
    tag(db, "Bakır", "commodity", "copper")
    tag(db, "Copper", "commodity", "copper")
    tag(db, "Enerji", "sector", "Energy")
    tag(db, "Asya", "region")
    tag(db, "BHP", "company", "BHP", 1)
    tag(db, "BHP Group", "company", "bhp", 1)
    tag(db, "Codelco", "company", None, 0)
    tag(db, "Bekleyen", "company", None, None, status="waiting")
    assert one()["entities"] == [
        {"type": "commodity", "key": "copper", "label": "copper", "us_listed": None},
        {"type": "company", "key": "BHP", "label": "BHP", "us_listed": True},
        {"type": "company", "key": "Codelco", "label": "Codelco", "us_listed": False},
        {"type": "region", "key": "Asya", "label": "Asya", "us_listed": None},
        {"type": "sector", "key": "Energy", "label": "Energy", "us_listed": None},
    ]


def test_a_us_ticker_and_the_same_letters_abroad_stay_two_companies(db):
    article(db, 1, companies=("Santander US", "Santander Madrid"))
    tag(db, "Santander US", "company", "SAN", 1)
    tag(db, "Santander Madrid", "company", "SAN", 0)
    assert [(e["key"], e["us_listed"]) for e in one()["entities"]] == [("SAN", False), ("SAN", True)]
    changes.plan(db, records(), "local", NOW)          # passes the contract


@pytest.mark.parametrize("kind,maps_to,us", [("company", "bhp", 1), ("company", None, 0), ("company", "2222.SR", 0),
                                             ("company", None, 1), ("commodity", "copper", None), ("sector", "Energy", None),
                                             ("other", None, None)])
def test_the_mapping_agrees_with_the_counter(kind, maps_to, us):
    row = {"tag": "Ad", "kind": kind, "maps_to": maps_to, "us_listed": us}
    mine, theirs = view.entity_of("Ad", row), _entity(row)
    if theirs is None:
        assert mine is None
    else:
        counter_kind, key = theirs
        assert mine[1] == key
        assert mine[0] == {"stock": "company", "non_us": "company"}.get(counter_kind, counter_kind)


def scan(db, day, outcome, site="emtia"):
    db.execute("INSERT INTO eye_scans (site, triggered_by, outcome, created_at) VALUES (?, 'unknown', ?, ?)",
               (site, outcome, f"{day}T10:00:00Z"))
    db.commit()


def test_day_records_count_in_code_and_tell_zero_from_unknown(db):
    article(db, 1, tags=("Bakır",))
    article(db, 2, tags=("Bakır",))
    tag(db, "Bakır", "commodity", "copper")
    scan(db, "2026-12-25", "complete")          # scanned, nothing new: zero
    scan(db, "2026-12-26", "complete")
    scan(db, "2026-12-26", "partial")
    days = records().days
    assert days["2026-12-26"] == {
        "day": "2026-12-26", "items": 2, "by_source": [{"source": "emtia", "items": 2}],
        "by_entity": [{"type": "commodity", "key": "copper", "us_listed": None, "items": 2}],
        "scans": [{"source": "emtia", "outcome": "complete", "count": 1}, {"source": "emtia", "outcome": "partial", "count": 1}]}
    assert days["2026-12-25"]["items"] == 0 and days["2026-12-25"]["scans"]
    assert "2026-12-24" not in days          # neither a post nor a scan: unknown, not zero
