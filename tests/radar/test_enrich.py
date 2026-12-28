"""E1a enrichment with made-up posts and a fake model: nothing is paid and no real model is reached."""

import json
from datetime import timedelta

import pytest

from agents.eye.tags import SecList
from shared import clock, runlog
from shared.ai.fake import FakeAI
from shared.radar import __main__ as cli
from shared.radar import enrich, evaluate, events, executor as executors, impacts, report, view
from tests.radar.helpers import NOW, article, radar_settings, tag

STRIKE = "Kurgu Madencilik, Örnek sahasında bakır üretimini grev nedeniyle 10 gün durdurdu."
COURT = "Örnek sahasındaki grev yüzünden günlük 450 ton ve aylık 13.500 ton bakır kaybı yaşandığı açıklandı."
LATER = "Örnek sahasında grev sona erdi, ancak bakır sevkiyatı hâlâ başlayamadı."
OTHER = "Zambiya'da sel nedeniyle bakır üretimi bu ay belirgin biçimde azaldı."
PRICE = "Bakır fiyatı Londra'da yüzde 1,2 düşerek tonu 9.000 dolara geriledi."


def subject(canonical="copper", mention="bakır", kind="commodity", role="subject", context=None, affects="own", refers=None):
    return {"type": kind, "canonical": canonical, "mention": mention, "context_quote": context, "refers_by": refers,
            "role": role, "affects": affects}


# what `change=` of these tests is as an extract.v4 movement
MOVEMENT = {"up": "rises", "down": "falls", "unchanged": "unchanged", "mixed": "mixed", "unknown": "unknown", None: None}


def claim(quote, **changes):
    """One extract.v4 claim as a model answers it; it names copper with the word its quote has. `change=` is turned into the
    movement that gives it."""
    written = "Bakır" if "Bakır" in quote else "bakır"
    base = {"ref": "c1", "kind": "driver", "attribution": "fact", "state": "happened", "effect": "supply_down", "cause": "disruption",
            "metric": "supply_volume", "change": "down", "subjects": [subject(mention=written)],
            "source_name": "Kurgu Madencilik", "source_class": "primary", "quote": quote, "anchor": "Örnek", "country": "Chile",
            "value_text": None, "unit": None, "currency": None, "period_text": None, "happened_on": None,
            "development": None, "reading": "stated", "cause_quote": None, "measure": None, "product": None, "market": None,
            "compared_to": None, "compared_words": None,
            "product_relation": None}
    out = {**base, **changes}
    change = out.pop("change")
    out.setdefault("movement", MOVEMENT[change])
    return out


def answer(*claims, kind="driver"):
    return {"article_kind": kind, "claims": list(claims)}


def linked(question, link):
    """A linking answer: `link` for the first candidate of every new development, or what `link(new)` says of each."""
    if "new" not in question:                              # the earlier, one-claim question
        return {"candidates": [{"candidate": 1, "relation": link, "reason": "test"}]}
    out = []
    for new in question["new"]:
        relation = link(new) if callable(link) else link
        out.append({"development": new["development"], "candidate": 1 if relation != "different" else None,
                    "relation": relation, "reason": "test"})
    return {"developments": out}


def answered(payload, answers):
    """One answer for a batch: the entry of each post, found by its text. A post mapped to a string breaks the whole answer."""
    entries = []
    for item in json.loads(payload)["articles"]:
        value = next((v for body, v in answers.items() if body in item["text"]), answer(kind="other"))
        if isinstance(value, str):
            return value
        entries.append({"article": item["article"], **value})
    return {"articles": entries}


class Model:
    """Answers extraction by the posts it sees, and linking with `link`."""

    def __init__(self, answers=None, link="different"):
        self.answers, self.link, self.links = answers or {}, link, []

    def __call__(self, job, system, prompt):
        if system in (events.SYSTEM, events.SYSTEM_V3):
            self.links.append(json.loads(prompt))
            return linked(self.links[-1], self.link)
        return answered(prompt, self.answers)


@pytest.fixture
def on(monkeypatch):
    radar_settings(monkeypatch, monthly_max_usd=10, enrich={"enabled": True, "executor": "api", "since": "2026-12-01"})


@pytest.fixture
def copper(db):
    tag(db, "Bakır", "commodity", maps_to="copper")


def fake(monkeypatch, model):
    return FakeAI(model).install(monkeypatch)


def run(db, now=NOW, **kwargs):
    kwargs.setdefault("seclist", SecList(lambda: []))
    with runlog.run(enrich.JOB) as r:
        return enrich.enrich_pending(db, r, now=now, **kwargs)


def post(db, n, body, day=26, **kwargs):
    return article(db, n, body=body, published=f"2026-12-{day}T09:00:00Z", created=f"2026-12-{day}T10:00:00Z", **kwargs)


def rows(db, sql, *args):
    return db.execute(sql, args).fetchall()


def test_nothing_is_asked_while_off_or_without_an_executor(db, monkeypatch):
    post(db, 1, STRIKE)
    model = fake(monkeypatch, Model())
    assert "enabled is false" in run(db).note
    radar_settings(monkeypatch, enrich={"enabled": True, "since": "2026-12-01"})
    assert "No executor" in run(db).note
    radar_settings(monkeypatch, enrich={"executor": "api", "since": None})          # nothing by itself
    assert run(db).ok == 0
    assert model.calls == [] and rows(db, "SELECT count(*) FROM radar_enrichments")[0][0] == 0


def test_a_claim_is_stored_with_code_made_keys_and_an_event(db, monkeypatch, on, copper):
    post(db, 1, STRIKE)
    fake(monkeypatch, Model({STRIKE: answer(claim(STRIKE, value_text="10 gün"))}))
    stats = run(db)
    assert (stats.ok, stats.claims, stats.rejected, stats.links.new, stats.waiting) == (1, 1, 0, 1, 0)
    stored = report.claims(db)[0]
    assert stored["verdict"] == "accepted" and stored["quote_start"] == 0
    assert stored["subjects"][0]["key"] == "commodity:copper"
    got = {(r["entity"], r["metric"], r["basis"]): r["direction"] for r in impacts.impacts([stored])}
    assert got[("commodity:copper", "price", "rule")] == "positive"
    assert got[("commodity:copper", "supply_volume", "reported")] == "negative"
    assert got[("group:users:copper", "input_cost", "hypothesis")] == "negative"
    spent = rows(db, "SELECT sum(usd) FROM radar_ai_spend")[0][0]
    assert spent == pytest.approx((1000 * 0.30 + 500 * 1.20) / 1_000_000)


def test_what_the_post_does_not_say_is_rejected_or_dropped(db, monkeypatch, on, copper):
    post(db, 1, STRIKE)
    company = [subject("Hayali Holding", "Hayali Holding", "company", "direct"),
               subject("Kurgu Madencilik", "Kurgu Madencilik", "company", "direct")]
    fake(monkeypatch, Model({STRIKE: answer(
        claim("Bu cümle yazıda hiç geçmiyor, model uydurdu."),
        claim(STRIKE, ref="c2", value_text="40 gün"),
        claim(STRIKE, ref="c3", subjects=company))}))
    stats = run(db)
    stored = report.claims(db)
    assert [c["verdict"] for c in stored] == ["rejected", "rejected", "flagged"] and stats.rejected == 2
    assert stored[0]["reasons"] == ["quote_missing"] and stored[1]["reasons"] == ["value_not_in_quote"]
    assert stored[2]["reasons"] == ["mention_not_found"]
    assert [(s["key"], s["evidence"]) for s in stored[2]["subjects"]] == [("company:name:hayali-holding", None),     # kept
                                                                          ("company:name:kurgu-madencilik", "quote")]
    assert {r["status"] for r in impacts.impacts([stored[2]]) if r["entity"] == "company:name:hayali-holding"} == {"unsupported"}


def test_an_entry_that_breaks_the_schema_fails_only_its_own_article(db, monkeypatch, on):
    post(db, 1, STRIKE, day=23)
    post(db, 2, OTHER, day=24)
    post(db, 3, PRICE, day=25)
    extra = claim(STRIKE, note="a field the schema does not have")
    model = fake(monkeypatch, Model({STRIKE: answer(extra), OTHER: answer(claim(OTHER, effect="price_will_rise"))}))
    stats = run(db)
    assert (stats.ok, stats.failed, stats.claims, len(model.calls)) == (1, 2, 0, 1)
    assert rows(db, "SELECT article_id, reason FROM radar_enrichments WHERE status = 'failed' ORDER BY article_id") == [
        (1, "bad_schema"), (2, "bad_schema")]


def test_articles_go_in_batches_and_one_that_failed_is_asked_alone(db, monkeypatch):
    radar_settings(monkeypatch, monthly_max_usd=10,
                   enrich={"enabled": True, "executor": "api", "since": "2026-12-01", "batch_size": 2})
    for n, body in enumerate((STRIKE, OTHER, PRICE), 1):
        post(db, n, body, day=22 + n)
    model = fake(monkeypatch, Model({PRICE: "not json"}))
    stats = run(db)
    assert (stats.ok, stats.failed) == (2, 1)
    assert [len(json.loads(prompt)["articles"]) for _, _, prompt in model.calls] == [2, 1]
    post(db, 4, LATER, day=26)
    run(db, NOW + timedelta(hours=21))
    assert [len(json.loads(prompt)["articles"]) for _, _, prompt in model.calls][2:] == [1, 1]
    assert rows(db, "SELECT purpose, articles, outcome, input_tokens FROM radar_executor_calls WHERE id = 1") == [
        ("extract", 2, "ok", 1000)]
    line = next(line for line in report.period(db, 7, NOW + timedelta(hours=21)) if line.startswith("Calls (api, deepseek:"))
    assert "): 4 · 5 article(s) in answered calls" in line          # the failed one was sent twice


def test_named_articles_stay_in_the_queue_until_answered(db, monkeypatch):
    radar_settings(monkeypatch, enrich={"enabled": True, "executor": "api", "since": None})
    post(db, 1, STRIKE, day=23)
    post(db, 2, OTHER, day=24)
    sub = Subscription(Model(), limit_after=0)
    assert run(db, executor=sub, ids=[1, 2, 99]).waiting == 2            # a limit: nothing is lost
    assert [r[0] for r in rows(db, "SELECT article_id FROM radar_queue")] == [1, 2]
    sub.left = 5
    later = run(db, NOW + timedelta(hours=5), executor=sub)              # not named again
    assert (later.ok, later.waiting) == (2, 0)
    assert run(db, NOW + timedelta(hours=6), executor=sub, ids=[1]).ok == 0       # answered: never asked twice
    assert rows(db, "SELECT count(*) FROM radar_queue")[0][0] == 2


def test_an_unchanged_article_is_asked_once_and_a_recovered_one_again(db, monkeypatch, on):
    post(db, 1, STRIKE)
    post(db, 2, "", cut=True)
    model = fake(monkeypatch, Model())
    assert (run(db).ok, run(db).ok) == (1, 0)
    assert len(model.calls) == 1
    assert rows(db, "SELECT status FROM radar_enrichments WHERE article_id = 2") == [("not_attempted",)]
    db.execute("UPDATE articles SET full_text = ?, text_missing = 0 WHERE id = 2", (LATER,))
    db.commit()
    assert run(db).ok == 1 and len(model.calls) == 2


def test_a_bad_answer_is_tried_again_only_later_and_only_three_times(db, monkeypatch, on):
    post(db, 1, STRIKE)
    model = fake(monkeypatch, Model({STRIKE: "not json"}))
    assert run(db).failed == 1
    assert run(db).failed == 0                                    # too soon
    for hours in (21, 42, 63):
        run(db, NOW + timedelta(hours=hours))
    assert len(model.calls) == 3


def test_the_ceiling_stops_the_paid_executor_before_the_call(db, monkeypatch):
    radar_settings(monkeypatch, monthly_max_usd=0.001, enrich={"enabled": True, "executor": "api", "since": "2026-12-01"})
    post(db, 1, STRIKE)
    model = fake(monkeypatch, Model())
    assert "monthly AI limit" in run(db).note
    assert model.calls == [] and rows(db, "SELECT count(*) FROM radar_enrichments")[0][0] == 0


class Subscription:
    """A stand-in subscription: free per call, and it can run out."""

    name, billing = "fake-subscription", "subscription"

    def __init__(self, model, limit_after=99, resume_at=None):
        self.answer_with, self.left, self.resume_at, self.calls = model, limit_after, resume_at, 0

    def problem(self):
        return None

    def model(self, conn=None):
        return "fake:subscription"

    def ask(self, system, payload, max_tokens, *, schema, run, conn):
        self.calls += 1
        if self.left <= 0:
            raise executors.QuotaExhausted("limit", resume_at=self.resume_at)
        self.left -= 1
        return executors.Answer(json.dumps(self.answer_with("extract", system, payload)), "fake:subscription")


def test_a_reached_subscription_limit_pauses_and_never_turns_to_the_paid_api(db, monkeypatch, on):
    radar_settings(monkeypatch, enrich={"batch_size": 1})
    post(db, 1, STRIKE, day=25)
    post(db, 2, OTHER, day=26)
    paid = fake(monkeypatch, Model())
    sub = Subscription(Model(), limit_after=1, resume_at=NOW + timedelta(hours=3))
    first = run(db, executor=sub)
    assert (first.ok, first.waiting) == (1, 1) and "paused until" in first.note
    assert "paused until" in run(db, NOW + timedelta(hours=1), executor=sub).note
    assert sub.calls == 2                                          # nothing is asked while it waits
    sub.left = 5
    later = run(db, NOW + timedelta(hours=4), executor=sub)
    assert (later.ok, later.waiting) == (1, 0)
    assert paid.calls == [] and rows(db, "SELECT count(*) FROM radar_ai_spend")[0][0] == 0
    statuses = [r[0] for r in rows(db, "SELECT status FROM radar_enrichments WHERE article_id = 2 ORDER BY id")]
    assert statuses == ["started", "not_sent", "started", "ok"]     # the try was given back


def test_a_limit_without_a_reset_time_waits_the_set_hours(db, on):
    post(db, 1, STRIKE)
    run(db, executor=Subscription(Model(), limit_after=0))
    assert rows(db, "SELECT resume_at FROM radar_ai_pauses") == [(clock.utc_iso(NOW + timedelta(hours=4)),)]


def test_a_killed_run_leaves_the_article_free(db, monkeypatch, on):
    post(db, 1, STRIKE)

    class Dies(Subscription):
        def ask(self, *args, **kwargs):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(db, executor=Dies(Model()))
    assert run(db, executor=Subscription(Model())).ok == 1
    assert [r[0] for r in rows(db, "SELECT status FROM radar_enrichments ORDER BY id")] == ["started", "interrupted", "started", "ok"]


def event_of(db):
    """article id → the events its claims are in."""
    where = {claim_id: event for event, ids in events.memberships(db).items() for claim_id in ids}
    return {article_id: where.get(claim_id) for claim_id, article_id in rows(db, "SELECT id, article_id FROM radar_claims")}


def test_one_development_becomes_one_event(db, monkeypatch, on, copper):
    court = "Örnek grevinde günlük 450 ton, aylık 13.500 ton bakır kaybı yaşandığı bildirildi."
    post(db, 1, COURT, day=23)
    post(db, 2, court, day=24)
    post(db, 3, LATER, day=25)
    post(db, 4, OTHER, day=26)
    post(db, 5, PRICE, day=26)
    model = Model({
        COURT: answer(claim(COURT)),
        court: answer(claim(court, source_name=None, source_class="none")),
        LATER: answer(claim(LATER)),
        OTHER: answer(claim(OTHER, anchor=None, country="Zambia", cause="weather")),
        PRICE: answer(claim(PRICE, kind="observation", effect="none", metric="price"), kind="price_only"),
    }, link=lambda new: "development" if "Örnek" in new["quotes"][0] else "different")
    fake(monkeypatch, model)
    stats = run(db).links
    where = event_of(db)
    assert len(model.links) == 1 and len(model.links[0]["new"]) == 2                     # one question for the whole run
    assert where[1] == where[2] == where[3] and where[4] != where[1] and where[5] is None
    assert (stats.new, stats.joined, stats.asked) == (2, 2, 1)      # the second report needed no question
    assert rows(db, "SELECT relation, decided_by FROM radar_event_claims ORDER BY id") == [
        ("first", "code"), ("same_report", "code"), ("development", "model"), ("first", "model")]
    text = "\n".join(report.event(db, where[1]))
    assert "3 article(s)" in text and "commodity:copper · price: positive (rule: supply, high)" in text
    assert "Events with something new: 2." in "\n".join(report.period(db, 7, NOW))


def test_a_related_post_is_linked_but_not_merged_and_a_wrong_link_can_be_removed(db, monkeypatch, on, copper):
    post(db, 1, COURT, day=23)
    post(db, 2, LATER, day=25)
    fake(monkeypatch, Model({COURT: answer(claim(COURT)), LATER: answer(claim(LATER))}, link="related"))
    run(db)
    where = event_of(db)
    assert where[1] != where[2]
    assert [r[0] for r in rows(db, "SELECT relation FROM radar_event_claims ORDER BY id")] == ["first", "first", "related"]
    db.execute("INSERT INTO radar_event_claims (event_id, claim_id, relation, decided_by, created_at) "
               "VALUES (?, 2, 'removed', 'user', 'x')", (where[2],))
    db.commit()
    assert event_of(db)[2] is None and run(db).links.new == 0      # a removed claim is not put back by itself


def test_stored_claims_are_measured_against_labels(db, monkeypatch, on, copper):
    post(db, 1, STRIKE, day=23)
    post(db, 2, PRICE, day=24)
    fake(monkeypatch, Model({STRIKE: answer(claim(STRIKE)),
                             PRICE: answer(claim(PRICE, kind="observation", effect="none", metric="price"), kind="price_only")}))
    run(db)
    values = evaluate.measure(db, {"articles": {
        "1": {"article_kind": "driver", "claims": [{"quote": STRIKE, "effect": "supply_down", "event": "A"}]},
        "2": {"article_kind": "price_only", "claims": []}}}, NOW)
    assert (values["effect_correct"], values["rejected_share"], values["price_only_recall"]) == (1.0, 0.0, 1.0)
    assert values["false_merge"] is None and values["monthly_usd"] > 0
    assert any(line.startswith("effect_correct: 1.00 (pass") for line in evaluate.lines(values))


def backlog(db, monkeypatch):
    """Two extracted posts; the second one's claim still waits for a "same event?" question."""
    radar_settings(monkeypatch, enrich={"batch_size": 1})
    post(db, 1, COURT, day=23)
    post(db, 2, LATER, day=25)
    answers = Model({COURT: answer(claim(COURT)), LATER: answer(claim(LATER)),          # OTHER shares nothing with them
                     OTHER: answer(claim(OTHER, anchor=None, country="Zambia", cause="weather", subjects=[]))},
                    link="development")
    model = fake(monkeypatch, answers)
    stats = run(db, max_calls=2)
    assert (stats.ok, stats.links.waiting, answers.links) == (2, 1, []) and "model-call limit" in stats.links.note
    return model, answers


@pytest.mark.parametrize("limited", [{"ids": [3]}, {"limit": 1}, {"ids": [3], "limit": 5}])
def test_a_limited_run_makes_no_call_for_the_backlog(db, monkeypatch, on, copper, limited):
    model, answers = backlog(db, monkeypatch)
    post(db, 3, OTHER, day=26)
    before = len(model.calls)
    stats = run(db, **limited)
    assert (stats.ok, len(model.calls) - before, answers.links) == (1, 1, [])
    assert [c["article_id"] for c in events.waiting(db)] == [2]          # still there, for a run that is not limited
    assert run(db).links.joined == 1 and len(answers.links) == 1


def test_naming_an_article_links_its_own_waiting_claim(db, monkeypatch, on, copper):
    _, answers = backlog(db, monkeypatch)
    assert run(db, ids=[2]).links.joined == 1 and len(answers.links) == 1


def test_a_run_makes_no_more_model_calls_than_its_limit(db, monkeypatch, on, copper):
    radar_settings(monkeypatch, enrich={"batch_size": 1})
    for n, body in enumerate((COURT, LATER, OTHER), 1):
        post(db, n, body, day=22 + n)
    model = fake(monkeypatch, Model({COURT: answer(claim(COURT)), LATER: answer(claim(LATER))}))
    stats = run(db, max_calls=2)
    assert len(model.calls) == 2 and "model-call limit" in stats.note and stats.waiting == 1
    assert rows(db, "SELECT count(*) FROM radar_enrichments WHERE article_id = 3")[0][0] == 0      # its try is not used
    radar_settings(monkeypatch, enrich={"max_calls_per_run": 0})
    run(db, max_calls=50)                                                       # a run can lower the limit, not raise it
    assert len(model.calls) == 2


def test_the_commands(db, monkeypatch, tmp_path, capsys):
    post(db, 1, STRIKE)
    model = fake(monkeypatch, Model())
    assert cli.main(["enrich"]) == 0
    assert "Off (radar.enrich.enabled is false)" in capsys.readouterr().out
    ids = tmp_path / "ids.txt"
    ids.write_text("1\n")
    assert cli.main(["enrich", "--dry", "--ids", str(ids)]) == 0
    assert "Waiting: 1 article(s)" in capsys.readouterr().out
    assert cli.main(["enrich-report", "--article", "1"]) == 0
    assert "Article 1" in capsys.readouterr().out
    assert cli.main(["enrich", "--limit", "x"]) == 2 and cli.main(["enrich-report", "--days"]) == 2
    assert cli.main(["enrich", "--limit", "-1"]) == 2 and cli.main(["enrich", "--max-calls", "-1"]) == 2
    capsys.readouterr()
    assert cli.main(["enrich", "--dry", "--ids", str(ids), "--limit", "5", "--max-calls", "6"]) == 0
    assert "Model calls: at most 6" in capsys.readouterr().out
    assert model.calls == [] and rows(db, "SELECT count(*) FROM radar_enrichments")[0][0] == 0


def test_the_published_view_cannot_read_the_new_tables(db):
    reader = view.connect()
    try:
        for table in ("radar_claims", "radar_events", "radar_enrichments"):
            with pytest.raises(Exception, match="prohibited|not authorized"):
                reader.execute(f"SELECT * FROM {table}")
    finally:
        reader.close()
