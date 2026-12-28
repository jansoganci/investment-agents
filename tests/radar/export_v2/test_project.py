"""The projection: what a database becomes in `radar.v2`. Made-up rows only."""

import copy
import json
from datetime import timedelta

import pytest

from shared.radar import impacts, view
from shared.radar.export_v2 import contract, project, source, sync
from shared.radar.export_v2.rules import Rules, family
from tests.radar.export_v2 import example
from tests.radar.export_v2.helpers import FIXTURES, SECRET, claim, enrichment, event, link, post, subject
from tests.radar.helpers import NOW


def build(now=NOW, rules=None):
    return sync.projection(now, rules)


def only(records):
    assert len(records) == 1
    return next(iter(records.values()))


def columns(record):
    return {(s["family"], s["entity"]): s["direction"] for s in record["signals"]}


@pytest.fixture
def strike(db):
    n = post(db, 1)
    ids = enrichment(db, n, claim(subjects=[subject("commodity:copper"), subject("company:name:kurgu", "direct", "context")]))
    return n, event(db, 1, n, *ids), ids


def test_a_claim_becomes_an_event_an_analysis_and_columns(db, strike):
    found = build()
    record = only(found.events)
    article_id = view.item_id("https://www.emtiadefteri.com/yazi-1/")          # the radar.v1 item id
    assert record["articles"] == [{"article_id": article_id, "relation": "first", "decided_by": "code"}]
    assert {e["key"] for e in record["entities"]} == {"commodity:copper", "company:name:kurgu"}
    assert columns(record)[("supply_pressure", "commodity:copper")] == "positive"
    assert columns(record)[("reported", "commodity:copper")] == "negative"
    assert columns(record)[("hypothesis", "group:users:copper")] == "negative"
    assert record["confidence"] == "high" and record["uncertainty"]["sources"] == 1
    analysis = found.analyses[article_id]
    assert (analysis["status"], analysis["stale"], analysis["events"]) == ("analyzed", False, [record["id"]])
    assert analysis["claims"] == [] and analysis["signals"] == []          # a claim belongs to one of the two


def test_no_text_of_the_post_leaves(db, strike):
    found = build()
    assert SECRET not in json.dumps([found.events, found.analyses, found.health])


@pytest.mark.parametrize("sql", ["SELECT quote FROM radar_claims", "SELECT value_text FROM radar_claims",
                                 "SELECT full_text FROM articles", "SELECT title FROM articles",
                                 "SELECT answer FROM radar_enrichments", "SELECT * FROM holdings"])
def test_sqlite_itself_refuses_the_text_columns(db, strike, sql):
    conn = source.connect()[0]
    with pytest.raises(Exception, match="prohibited|not authorized|no such table"):
        conn.execute(sql).fetchall()
    conn.close()


def test_the_same_database_gives_the_same_records_later(db, strike):
    first, later = build(), build(NOW + timedelta(hours=30))
    assert (first.events, first.analyses) == (later.events, later.analyses)          # nothing is re-sent for a new day


def test_drivers_are_never_merged_into_one_direction(db):
    n = post(db, 1)
    ids = enrichment(db, n, claim(), claim(effect="supply_up", change="up"),
                     claim(effect="demand_down", metric="demand_volume"))
    event(db, 1, n, *ids)
    found = columns(only(build().events))
    assert found[("supply_pressure", "commodity:copper")] == "mixed"          # within one column only
    assert found[("demand_pressure", "commodity:copper")] == "negative"
    assert ("inventory_pressure", "commodity:copper") not in found


@pytest.mark.parametrize("changes, status", [
    ({"state": "planned"}, "planned"), ({"attribution": "allegation"}, "allegation"),
    ({"attribution": "forecast", "state": "forecast"}, "forecast"), ({"reasons": ["capacity_wording"]}, "capacity")])
def test_what_is_not_a_fact_never_sits_in_a_column_of_facts(db, changes, status):
    n = post(db, 1)
    event(db, 1, n, *enrichment(db, n, claim(**changes)))
    rows = only(build().events)["signals"]
    assert rows and not any(s["counted"] for s in rows)
    assert {s["status"] for s in rows} == {status}
    assert {s["family"] for s in rows} == {"forecast" if status == "forecast" else "unconfirmed"}


@pytest.mark.parametrize("bad", [{"evidence": None}, {"counted": False}, {"key": "commodity:unlisted:x\u0001"}])
def test_only_validated_entities_and_their_signals_leave(db, bad):
    n = post(db, 1)
    event(db, 1, n, *enrichment(db, n, claim(subjects=[{**subject("commodity:copper"), **bad}])))
    record = only(build().events)
    assert record["entities"] == [] and record["signals"] == [] and len(record["claims"]) == 1


def test_a_rejected_or_opinion_claim_is_counted_but_not_exported(db):
    n = post(db, 1)
    enrichment(db, n, claim(verdict="rejected"), claim(kind="opinion", attribution="opinion"))
    record = only(build().analyses)
    assert record["claims"] == [] and record["signals"] == [] and record["entities"] != []
    assert record["counts"] == {"accepted": 1, "flagged": 0, "rejected": 1}


def test_a_price_that_only_moved_stays_with_its_article(db):
    n = post(db, 1)
    enrichment(db, n, claim(kind="statement", metric="price", change="down", effect="none", anchor=None), kind="price_only")
    found = build()
    record = only(found.analyses)
    assert found.events == {} and record["status"] == "analyzed"          # a bare statement waits for no event
    facts = {(s["family"], s["entity"]): s["direction"] for s in record["signals"] if s["counted"]}
    assert facts == {("observed", "commodity:copper"): "negative"}          # hypotheses differ between rules versions


def test_processing_status_and_freshness(db):
    waiting, failed, no_text, pending, stale, never = [post(db, n) for n in range(1, 7)]
    enrichment(db, waiting, claim())                                       # no event yet
    enrichment(db, failed, status="failed")
    enrichment(db, no_text, status="not_attempted")
    enrichment(db, pending, status="started")
    enrichment(db, stale, at="2026-12-26T08:00:00Z")
    enrichment(db, stale, status="failed", digest="hash-2")                # the text changed and was not read again
    found = build()
    by_status = {r["article_id"]: (r["status"], r["stale"]) for r in found.analyses.values()}
    ids = [view.item_id(f"https://www.emtiadefteri.com/yazi-{n}/") for n in range(1, 7)]
    assert [by_status.get(i) for i in ids] == [("waiting_link", False), ("failed", False), ("no_text", False),
                                               ("pending", False), ("analyzed", True), None]
    assert found.health == {"last_analyzed_at": "2026-12-27T08:00:00Z", "analyzed": 1, "waiting_link": 1, "failed": 1,
                            "no_text": 1, "pending": 1, "not_analyzed": 1, "paused_until": None,
                            "rules_version": found.health["rules_version"], "prompt_version": 2, "schema_version": 2}


def test_a_newer_answer_replaces_the_older_one(db, strike):
    n, event_id, _ = strike
    enrichment(db, n, claim(effect="supply_up", change="up"), at="2026-12-27T09:00:00Z")
    found = build()
    assert found.events == {}                                             # its claim is no longer current
    assert found.known[("event", event_id)] == "2026-12-26"
    assert only(found.analyses)["status"] == "waiting_link"


def test_a_removed_link_takes_the_claim_out(db, strike):
    n, event_id, ids = strike
    link(db, event_id, ids[0], "removed", "user")
    assert build().events == {}


def test_related_events_and_articles(db):
    one, two = post(db, 1), post(db, 2, day=27)
    first = event(db, 1, one, *enrichment(db, one, claim()))
    later = enrichment(db, two, claim(subjects=[subject("commodity:copper")], country="Peru"))
    second = event(db, 2, two, *later)
    link(db, first, later[0], "related", "model")
    found = build()
    assert found.events[first]["related"] == [second] and found.events[second]["related"] == [first]
    assert [a["relation"] for a in found.events[first]["articles"]] == ["first", "related"]


def test_the_window_drops_old_articles_and_their_events(db):
    old, new = post(db, 1, day=20, month=9), post(db, 2)
    ids = enrichment(db, old, claim()) + enrichment(db, new, claim(change="up", effect="supply_up"))
    gone = event(db, 1, old, *enrichment(db, old, claim(), at="2026-12-27T09:00:00Z"))
    kept = event(db, 2, old, *enrichment(db, new, claim(), at="2026-12-27T09:00:00Z"))
    found = build()
    assert list(found.events) == [kept] and found.events[kept]["first_article_id"] is None      # no dangling reference
    assert len(found.analyses) == 1
    assert found.known[("event", gone)] < found.window["from"] and ids


def test_without_enrichment_tables_there_is_nothing_to_export(env):
    import sqlite3

    env["data"].mkdir(parents=True)
    from shared import config
    sqlite3.connect(config.db_path()).execute("CREATE TABLE articles (id INTEGER)").connection.close()
    with pytest.raises(source.SourceError):
        source.snapshot(NOW)


def test_rows_of_the_newer_rules_keep_their_driver(db):
    """rules version 3 says which driver a row comes from: it is used as said."""
    def v3(claims):
        return [{"entity": "commodity:copper", "metric": "price", "direction": "positive", "basis": "rule", "via": "inventory",
                 "status": "confirmed", "confidence": "high", "claim_ids": [c["id"] for c in claims]}]
    n = post(db, 1)
    event(db, 1, n, *enrichment(db, n, claim()))
    record = only(build(rules=Rules(v3, 3)).events)
    assert columns(record) == {("inventory_pressure", "commodity:copper"): "positive"} and record["rules_version"] == 3


@pytest.mark.parametrize("row, expected", [
    ({"basis": "observed", "status": "confirmed", "metric": "price", "via": None}, "observed"),
    ({"basis": "rule", "status": "confirmed", "metric": "price", "via": "demand"}, "demand_pressure"),
    ({"basis": "reported", "status": "confirmed", "metric": "margin", "via": None}, "reported"),
    ({"basis": "hypothesis", "status": "confirmed", "metric": "input_cost", "via": "supply"}, "hypothesis"),
    ({"basis": "reported", "status": "unsupported", "metric": "price", "via": None}, None),
    ({"basis": "reported", "status": "unlisted", "metric": "price", "via": None}, None)])
def test_the_column_of_a_row(row, expected):
    assert family({"entity": "commodity:copper", **row}) == expected


def test_long_records_are_cut_and_say_so(db):
    n = post(db, 1)
    event(db, 1, n, *enrichment(db, n, *[claim() for _ in range(contract.MAX_CLAIMS + 5)]))
    record = only(build().events)
    assert len(record["claims"]) == contract.MAX_CLAIMS and record["uncertainty"]["truncated"]
    contract.check_event(record)


# --- with extract.v3 (skipped until it is merged) --------------------------------------------------------------------------

v3 = pytest.mark.skipif(impacts.RULES_VERSION < 3, reason="extract.v3 is not in this checkout")


@v3
def test_a_seen_price_move_of_v3_is_observed(db):
    n = post(db, 1)
    enrichment(db, n, claim(kind="observation", metric="price", effect="none", reading="stated", development="d1"),
               prompt=3, schema=3, kind="price_only")
    record = only(build().analyses)
    assert [(s["family"], s["direction"], s["basis"]) for s in record["signals"]] == [("observed", "negative", "observed")]
    assert record["claims"][0]["reading"] == "stated"


@v3
def test_my_decision_about_a_name_reclassifies_the_record(db):
    from shared.radar import mappings

    n = post(db, 1)
    unlisted = {**subject("commodity:copper"), "name": "copper concentrate", "key": "commodity:unlisted:copper-concentrate",
                "slug": "copper-concentrate", "counted": False, "listed": False, "pending": "similar_asset"}
    event(db, 1, n, *enrichment(db, n, claim(subjects=[unlisted], reading="stated", development="d1"), prompt=3, schema=3))
    assert only(build().events)["entities"] == []
    mappings.record(db, "commodity", "copper concentrate", "same", "commodity:copper")
    record = only(build().events)
    assert [e["key"] for e in record["entities"]] == ["commodity:copper"]
    assert columns(record)[("supply_pressure", "commodity:copper")] == "positive"


# --- the contract and the frontend's example -------------------------------------------------------------------------------

def edited(doc: dict, edits: list) -> dict:
    out = copy.deepcopy(doc)
    for path, value in edits:
        *parents, last = path.split(".")
        node = out
        for part in parents:
            node = node[int(part)] if isinstance(node, list) else node[part]
        node[int(last) if isinstance(node, list) else last] = value
    return out


CASES = json.loads((FIXTURES / "contract_cases.json").read_text(encoding="utf-8"))
EXAMPLE = json.loads((FIXTURES / "consumer_example.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("on, case", [(on, case) for on in ("batch", "commit") for case in CASES[on]],
                         ids=lambda v: v if isinstance(v, str) else v["name"])
def test_contract_cases(on, case):
    doc = edited(EXAMPLE["batches"][0] if on == "batch" else EXAMPLE["commit"], case["set"])
    check = (lambda: contract.check(doc, 5)) if on == "batch" else (lambda: contract.check_commit(doc))
    if case["ok"]:
        check()
    else:
        with pytest.raises(contract.ContractError):
            check()


def test_the_frontend_example_is_what_the_projection_builds():
    assert example.build() == EXAMPLE, "run: uv run python -m tests.radar.export_v2.example"
    families = {s["family"] for b in EXAMPLE["batches"] for kind in ("events", "analyses") for r in b[kind]
                for s in r["signals"]}
    assert families == {"observed", "supply_pressure", "inventory_pressure", "reported", "forecast", "hypothesis",
                        "unconfirmed"}
