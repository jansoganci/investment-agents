import copy
from datetime import timedelta

import pytest

from shared.radar import changes, contract, view
from tests.radar.helpers import NOW, article, radar_settings, tag


def plan(db, target="local", now=NOW):
    conn = view.connect()
    try:
        current = view.build(conn, now)
    finally:
        conn.close()
    return changes.plan(db, current, target, now)


def deliver(db, target="local", now=NOW):
    batches = plan(db, target, now)
    for batch in batches:
        changes.acknowledge(db, target, batch, now)
    return batches


def ids(batches):
    return [i["title"] for b in batches for i in b.doc["items"]]


def test_the_first_plan_holds_everything_newest_first_and_writes_nothing(db):
    article(db, 1, published="2026-12-20T09:00:00Z")
    article(db, 2, published="2026-12-26T09:00:00Z")
    batches = plan(db)
    assert ids(batches) == ["Başlık 2", "Başlık 1"]
    assert [d["day"] for b in batches for d in b.doc["days"]] == ["2026-12-20", "2026-12-26"]
    assert db.execute("SELECT count(*) FROM radar_deliveries").fetchone() == (0,)
    again = plan(db)
    assert [b.doc["batch_id"] for b in again] == [b.doc["batch_id"] for b in batches]          # not acknowledged: sent again


def test_after_an_acknowledgement_nothing_is_left(db):
    article(db, 1)
    deliver(db)
    assert plan(db) == []
    assert plan(db, now=NOW + timedelta(days=1)) == []


def test_only_what_changed_is_sent_again(db):
    article(db, 1)
    article(db, 2, cut=True, published="2026-12-25T09:00:00Z")
    deliver(db)
    db.execute("UPDATE articles SET sentence = 'Oil fell 2%.', text_missing = 0 WHERE title = 'Başlık 2'")          # recovered
    db.commit()
    batches = deliver(db)
    assert ids(batches) == ["Başlık 2"]
    assert [d["day"] for b in batches for d in b.doc["days"]] == []          # its day counts did not change
    assert plan(db) == []


def test_a_later_classification_changes_the_item_and_its_day(db):
    article(db, 1, tags=("Bakır",))
    deliver(db)
    tag(db, "Bakır", "commodity", "copper")
    batches = plan(db)
    assert ids(batches) == ["Başlık 1"] and [d["day"] for b in batches for d in b.doc["days"]] == ["2026-12-26"]


def test_batches_are_no_larger_than_the_setting_and_can_be_taken_one_at_a_time(db, monkeypatch):
    radar_settings(monkeypatch, records_per_batch=2)
    for n in range(5):
        article(db, n)
    batches = plan(db)          # 5 items and 1 day
    assert [len(b.doc["items"]) + len(b.doc["days"]) for b in batches] == [2, 2, 2]
    changes.acknowledge(db, "local", batches[0], NOW)
    assert len(plan(db)) == 2


def test_each_target_has_its_own_state(db):
    article(db, 1)
    deliver(db, "dev")
    assert plan(db, "dev") == [] and ids(plan(db, "prod")) == ["Başlık 1"]


def test_leaving_the_window_removes_from_the_receiver_but_not_from_the_database(db):
    article(db, 1, published="2026-09-29T09:00:00Z")
    article(db, 2, published="2026-12-26T09:00:00Z")
    deliver(db)
    (batch,) = deliver(db, now=NOW + timedelta(days=1))
    assert batch.doc["remove"]["days"] == ["2026-09-29"]
    assert len(batch.doc["remove"]["items"]) == 1 and batch.doc["window"]["from"] == "2026-09-30"
    assert plan(db, now=NOW + timedelta(days=1)) == []
    assert db.execute("SELECT count(*) FROM articles").fetchone() == (2,)


def test_an_expired_undated_item_leaves_too(db):
    article(db, 1, published=None, created="2026-09-29T09:00:00Z")
    deliver(db)
    (batch,) = plan(db, now=NOW + timedelta(days=1))
    assert batch.doc["remove"]["days"] == ["unknown"] and len(batch.doc["remove"]["items"]) == 1


def test_a_shorter_window_removes_the_older_items(db, monkeypatch):
    article(db, 1, published="2026-12-01T09:00:00Z")
    deliver(db)
    radar_settings(monkeypatch, window_days=7)
    (batch,) = plan(db)
    assert len(batch.doc["remove"]["items"]) == 1


@pytest.mark.parametrize("kind,key,day", [("item", "a" * 64, "2026-12-26"), ("item", "b" * 64, "2026-01-01"),
                                          ("day", "2026-12-20", "2026-12-20")])
def test_a_removal_that_time_does_not_explain_is_refused(db, kind, key, day):
    """An empty or wrong database must never wipe what the receiver holds."""
    db.execute("INSERT INTO radar_deliveries (target, kind, key, op, hash, window_day, batch_id, delivered_at) "
               "VALUES ('local', ?, ?, 'upsert', 'h', ?, 'b', 'x')", (kind, key, day))
    db.commit()
    with pytest.raises(changes.ChangeRefused):
        plan(db)


def test_the_delivery_log_is_append_only(db):
    article(db, 1)
    deliver(db)
    for sql in ("DELETE FROM radar_deliveries", "UPDATE radar_deliveries SET hash = 'x'"):
        with pytest.raises(Exception, match="append-only"):
            db.execute(sql)


@pytest.mark.parametrize("spoil", [
    lambda d: d.update(portfolio=[]),
    lambda d: d.update(contract="radar.v2"),
    lambda d: d["items"][0].update(full_text="x"),
    lambda d: d["items"][0].pop("url"),
    lambda d: d["items"][0].update(url="https://user:pass@x.com/a"),
    lambda d: d["items"][0].update(url="https://x.com/a?token=1"),
    lambda d: d["items"][0].update(summary_status="ready"),
    lambda d: d["items"][0].update(summary_en="x" * 601),
    lambda d: d["items"][0]["entities"].append({"type": "holding", "key": "KO", "label": "KO", "us_listed": None}),
    lambda d: d["days"][0].update(items=-1),
    lambda d: d["remove"]["items"].append("not-an-id"),
])
def test_anything_outside_the_contract_is_refused(db, spoil):
    article(db, 1)
    doc = copy.deepcopy(plan(db)[0].doc)
    contract.check(doc, 50)
    spoil(doc)
    with pytest.raises(contract.ContractError):
        contract.check(doc, 50)


def test_a_batch_above_the_record_limit_is_refused(db):
    article(db, 1)
    with pytest.raises(contract.ContractError):
        contract.check(plan(db)[0].doc, 1)
