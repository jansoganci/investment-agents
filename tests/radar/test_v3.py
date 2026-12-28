"""The rules of extract.v3 (which v4 keeps) on the made-up posts of docs/radar_eval/synthetic_examples.json, with a fake model:
what code must do with what a model points at. No model, no network, a throwaway database."""

import json
from pathlib import Path

import pytest

from agents.eye.extract import slugify
from shared import config
from shared.db import migrations
from shared.radar import __main__ as cli
from shared.radar import enrich, evaluate, events, extract, impacts, mappings, replay, report, view
from tests.radar.helpers import NOW, article, radar_settings, tag
from tests.radar.test_enrich import MOVEMENT, Model, answer, claim, fake, on, post, rows, run, subject  # noqa: F401

EXAMPLES = json.loads((config.ROOT / "docs" / "radar_eval" / "synthetic_examples.json").read_text(encoding="utf-8"))
POSTS = {p["id"]: p for p in EXAMPLES["posts"]}
FIELDS = list(extract.ARTICLE_SCHEMA["properties"]["claims"]["items"]["properties"])
STRIKE = "Örnek sahasında grev nedeniyle bakır üretimini durdurdu."


def model_claim(raw: dict) -> dict:
    """An example claim with the shortened fields filled in."""
    full = {**EXAMPLES["defaults"]["claim"], "measure": None, "product": None, "market": None, "compared_to": None,
            "compared_words": None, "product_relation": None, **raw}
    full.setdefault("movement", MOVEMENT[full.pop("change")])          # the examples are written as v3 answers
    full["subjects"] = [{**EXAMPLES["defaults"]["subject"], "context_quote": None, "refers_by": None, "affects": "own", **s}
                        for s in raw["subjects"]]
    return {name: full[name] for name in FIELDS}


def answers(*ids):
    return {POSTS[i]["text"].split(".")[0]: answer(*map(model_claim, POSTS[i]["model_answer"]), kind=POSTS[i]["article_kind"])
            for i in ids}


@pytest.fixture
def metals(db):
    for name, to in (("Bakır", "copper"), ("Nikel", "nickel")):
        tag(db, name, "commodity", maps_to=to)


def stored(db, article_id=None):
    return {(c["article_id"], c["ref"]): c for c in report.claims(db) if article_id in (None, c["article_id"])}


def where_supported(found: dict) -> str:
    if found.get("listed") is False:
        return "unlisted"
    return found.get("evidence") or ("title" if found.get("seen") == "title" else None)


@pytest.mark.parametrize("name", list(POSTS))
def test_the_synthetic_examples(db, monkeypatch, on, metals, name):
    post_, expected = POSTS[name], POSTS[name]["expected"]
    post(db, 1, post_["text"], title=post_["title"])
    fake(monkeypatch, Model(answers(name)))
    run(db)
    claims = {c["ref"]: c for c in report.claims(db)}
    assert set(claims) == set(expected)
    for ref, want in expected.items():
        found = claims[ref]
        rows_ = impacts.impacts([found])
        for raw, stored_subject in zip(next(m for m in post_["model_answer"] if m["ref"] == ref)["subjects"], found["subjects"]):
            code = want["subjects"][raw["canonical"]]
            if code in ("quote", "context", "topic", "title", "unlisted"):
                assert where_supported(stored_subject) == code, (ref, raw["canonical"])
            else:
                assert stored_subject["evidence"] is None and code in found["reasons"], (ref, raw["canonical"], found["reasons"])
        if want["class"] == "confirmed":
            assert impacts.status(found) == "confirmed"
        elif want["class"] == "unsupported":
            assert not evaluate.counted(found) and {r["status"] for r in rows_} <= {"unsupported"}
        else:                                                    # planned, capacity, forecast
            assert impacts.status(found) == want["class"] and not evaluate.counted(found)


def test_what_is_not_counted_is_never_counted(db, monkeypatch, on, metals):
    """An unlisted asset, an unverified company and a conclusion of the model's own give no counted signal."""
    text = f"Kurgu Madencilik açıklaması: Örnek sahasında grev var. {STRIKE} Ferrokrom üretimi de durdu."
    post(db, 1, text)
    fake(monkeypatch, Model({STRIKE: answer(
        claim("Ferrokrom üretimi de durdu.", subjects=[subject("ferrochrome", "Ferrokrom")]),
        claim(STRIKE, ref="c2", subjects=[subject("Uydurma Holding", "Kurgu Madencilik", "company",
                                                  context="Kurgu Madencilik açıklaması: Örnek sahasında grev var.")]),
        claim(STRIKE, ref="c3", reading="inferred"))}))
    run(db)
    one, two, three = report.claims(db)
    assert one["subjects"][0]["key"] == "commodity:unlisted:ferrochrome" and one["reasons"] == ["entity_unlisted"]
    assert two["reasons"] == ["mention_unverified"] and two["subjects"][0]["counted"] is False
    assert impacts.status(three) == "hypothesis"
    for found in (one, two, three):
        assert not evaluate.counted(found)
        assert not any(r["status"] == "confirmed" for r in impacts.impacts([found]))
    assert impacts.price_signals(impacts.impacts([three])) == {"commodity:copper": {"hypothesis": "positive"}}


def test_the_price_columns_are_never_put_together(db, monkeypatch, on, metals):
    seen = "Bakır fiyatı Londra'da yüzde 1 geriledi."
    supply = "Örnek sahasındaki grev bakır arzını kesti."
    demand = "Çin'de bakır talebi belirgin biçimde azaldı."
    later = "Bir kuruma göre bakır fiyatı yıl sonunda yükselecek."
    post(db, 1, f"{seen} {supply} {demand} {later}")
    fake(monkeypatch, Model({seen: answer(
        claim(seen, kind="observation", effect="none", cause=None, metric="price"),
        claim(supply, ref="c2"),
        claim(demand, ref="c3", effect="demand_down", metric="demand_volume"),
        claim(later, ref="c4", kind="statement", attribution="forecast", state="forecast", effect="none", metric="price",
              change="up"))}))
    run(db)
    found = impacts.impacts(report.claims(db))
    assert impacts.price_signals(found) == {"commodity:copper": {
        "observed": "negative", "supply_pressure": "positive", "demand_pressure": "negative", "forecast": "positive"}}
    groups = [(r["entity"], r["via"], r["direction"]) for r in found if r["basis"] == "hypothesis"]
    assert ("group:producers:copper", "supply_pressure", "positive") in groups
    assert ("group:producers:copper", "demand_pressure", "negative") in groups and len(groups) == 4      # none from a seen move
    text = "\n".join(report._impact_lines(found))                                        # what a report prints
    assert ("commodity:copper · price columns — observed: negative | supply pressure: positive | demand pressure: negative | "
            "inventory pressure: - | forecast: positive | hypothesis: -") in text
    assert not hasattr(impacts, "price_directions")


# --- names --------------------------------------------------------------------------------------------------------------

def company_post(db, monkeypatch, name, written, n=1):
    sentence = f"{written} sahasında grev nedeniyle üretim durdu."
    post(db, n, sentence)
    fake(monkeypatch, Model({sentence: answer(claim(sentence, subjects=[subject(name, written, "company", "direct")]))}))
    run(db)
    return stored(db, n)[(n, "c1")]["subjects"][0]


def test_a_close_company_name_is_never_merged_by_itself(db, monkeypatch, on):
    tag(db, "Kurgu Madencilik", "company", maps_to="KRG", us=1)
    found = company_post(db, monkeypatch, "Kurgu Madencilik Nikel", "Kurgu Madencilik Nikel")
    assert found["key"] == "company:name:kurgu-madencilik-nikel" and found["counted"] is False
    assert found["pending"] == "similar_company" and found["similar"] == ["Kurgu Madencilik"]
    same = company_post(db, monkeypatch, "Kurgu Madencilik", "Kurgu Madencilik", n=2)
    assert same["counted"] is True and same["key"] != found["key"]


def test_only_ambiguous_and_significant_names_are_put_to_me(db, monkeypatch, on, metals):
    tag(db, "Kurgu Madencilik", "company", maps_to="KRG", us=1)
    company_post(db, monkeypatch, "Kurgu Madencilik Nikel", "Kurgu Madencilik Nikel")             # ambiguous, significant
    plain = "Ferrokrom üretimi grev nedeniyle durdu."                                             # unknown, not ambiguous
    mixed = "Bakır konsantresi üretimi grev nedeniyle durdu."                                     # could be copper
    planned = "Bakır cevheri üretimi gelecek ay duracak."                                         # ambiguous, not significant
    post(db, 2, f"{plain} {mixed} {planned}")
    fake(monkeypatch, Model({plain: answer(
        claim(plain, subjects=[subject("ferrochrome", "Ferrokrom")]),
        claim(mixed, ref="c2", subjects=[subject("copper concentrate", "Bakır konsantresi")]),
        claim(planned, ref="c3", state="planned", subjects=[subject("copper ore", "Bakır cevheri")]))}))
    run(db)
    items = {i["name"]: i for i in mappings.pending(report.claims(db))}
    assert {name for name, i in items.items() if i["escalate"]} == {"Kurgu Madencilik Nikel", "copper concentrate"}
    assert not items["ferrochrome"]["escalate"] and not items["copper ore"]["escalate"]
    text = "\n".join(report.review(db))
    assert "To decide: 2." in text and "ferrochrome" not in text and "Waiting, not for you to decide: 2" in text
    assert "ferrochrome" in "\n".join(report.review(db, everything=True))
    assert "To decide: 2." in "\n".join(report.period(db, 7, NOW))


def test_my_decision_is_reused_kept_as_history_and_can_be_taken_back(db, monkeypatch, on, metals, capsys):
    sentence = "Bakır konsantresi üretimi grev nedeniyle durdu."
    post(db, 1, sentence)
    fake(monkeypatch, Model({sentence: answer(claim(sentence, subjects=[subject("copper concentrate", "Bakır konsantresi")]))}))
    run(db)
    stored_row = rows(db, "SELECT subjects, reasons FROM radar_claims")
    argv = ["enrich-map", "--kind", "commodity", "--name", "copper concentrate"]
    counted = lambda: evaluate.counted(report.claims(db)[0])                                    # noqa: E731
    assert not counted()
    assert cli.main(argv + ["--same", "commodity:copper"]) == 0
    assert counted() and report.claims(db)[0]["subjects"][0]["key"] == "commodity:copper"
    assert mappings.pending(report.claims(db)) == []
    assert cli.main(argv + ["--ignore"]) == 0 and not counted()
    assert cli.main(argv + ["--reset"]) == 0 and report.claims(db)[0]["subjects"][0]["key"].startswith("commodity:unlisted:")
    assert cli.main(argv + ["--new"]) == 0 and counted()
    assert rows(db, "SELECT decision FROM radar_mappings ORDER BY id") == [("same",), ("ignore",), ("reset",), ("new",)]
    assert rows(db, "SELECT subjects, reasons FROM radar_claims") == stored_row                 # history is not rewritten
    for bad in ("DELETE FROM radar_mappings", "UPDATE radar_mappings SET decision = 'new'"):
        with pytest.raises(Exception, match="append-only"):
            db.execute(bad)
    assert cli.main(argv + ["--same", "company:x"]) == 2 and cli.main(argv) == 2
    capsys.readouterr()


# --- events -------------------------------------------------------------------------------------------------------------

def test_two_new_posts_of_one_run_are_compared_in_one_question(db, monkeypatch, on, metals):
    first = "Örnek sahasında grev nedeniyle bakır üretimi durdu."
    second = "Örnek sahasında grev sona erdi, bakır sevkiyatı başlayamadı."
    post(db, 1, first, day=25)
    post(db, 2, second, day=26)
    model = Model({first: answer(claim(first)), second: answer(claim(second))}, link="development")
    fake(monkeypatch, model)
    stats = run(db).links
    assert (stats.new, stats.joined, stats.asked, len(events.memberships(db))) == (1, 1, 1, 1)
    question = model.links[0]
    assert [n["development"] for n in question["new"]] == [2] and len(question["candidates"]["2"]) == 1


def test_an_unusable_linking_answer_joins_nothing(db, monkeypatch, on, metals):
    first = "Örnek sahasında grev nedeniyle bakır üretimi durdu."
    second = "Örnek sahasında grev sona erdi, bakır sevkiyatı başlayamadı."
    post(db, 1, first, day=25)
    post(db, 2, second, day=26)

    class Wrong(Model):
        def __call__(self, job, system, prompt):
            if system == events.SYSTEM_V3:
                return {"developments": [{"development": 2, "candidate": 9, "relation": "development", "reason": "x"}]}
            return super().__call__(job, system, prompt)

    fake(monkeypatch, Wrong({first: answer(claim(first)), second: answer(claim(second))}))
    stats = run(db).links
    assert (stats.new, stats.joined, len(events.memberships(db))) == (2, 0, 2)


# --- stored answers of the earlier version -------------------------------------------------------------------------------

def v2_answer(quote, name="copper"):
    base = model_claim({"ref": "c1", "effect": "supply_down", "metric": "supply_volume", "change": "down", "quote": quote,
                        "subjects": []})
    base["change"] = "down"
    old = {k: base[k] for k in extract.ARTICLE_SCHEMAS[2]["properties"]["claims"]["items"]["properties"]}
    old["subjects"] = [{"type": "commodity", "name": name, "role": "direct"}]
    return {"article": 1, "article_kind": "driver", "claims": [old]}


def store_v2(db, body):
    """An article answered under extract.v2, as the database of the run that made it holds it."""
    post(db, 1, body)
    row = db.execute("SELECT id, title, full_text, published_at, created_at, tags, text_missing, companies FROM articles").fetchone()
    item = enrich.prepare(row, view.cfg()["enrich"]["max_input_chars"])
    entry = json.dumps(v2_answer(STRIKE), ensure_ascii=False)
    db.execute("INSERT INTO radar_enrichments (article_id, input_hash, prompt_version, schema_version, status, article_kind, "
               "answer, created_at) VALUES (1, ?, 2, 2, 'ok', 'driver', ?, '2026-12-27T10:00:00Z')", (item["hash"], entry))
    db.commit()


def test_a_stored_answer_of_each_version_is_read_with_its_own_schema():
    old = json.dumps(v2_answer(STRIKE))
    kind, claims = extract.stored(old, 2)
    assert kind == "driver" and claims[0]["version"] == 2 and claims[0]["subjects"][0]["name"] == "copper"
    assert extract.stored(old, 3) is None and extract.stored(old) is None and extract.stored(old, 9) is None


def test_replay_reads_v2_answers_and_keeps_their_rules(db, monkeypatch, on, metals, capsys):
    store_v2(db, f"Bakır piyasasında gelişme var. {STRIKE}")
    before = "\n".join(db.iterdump())
    target = __import__("sqlite3").connect(":memory:")
    built = replay.rebuild(db, target, view.cfg()["enrich"])
    [found] = report.claims(target)
    assert built.skipped == [] and found["reading"] is None and found["subjects"][0]["evidence"] == "quote"
    assert {(kind, name) for kind, name, _ in evaluate.counted(found)} == {("commodity", "copper")}
    target.close()
    assert cli.main(["enrich-replay"]) == 0
    assert "Replay of 1 stored answer(s)" in capsys.readouterr().out
    assert "\n".join(db.iterdump()) == before


def test_replay_reads_a_database_from_before_the_mapping_table(db, monkeypatch, on, metals):
    store_v2(db, f"Bakır piyasasında gelişme var. {STRIKE}")
    db.execute("DROP TABLE radar_mappings")
    db.commit()
    assert "Replay of 1 stored answer(s)" in replay.run(db, view.cfg()["enrich"])[0]


# --- schema ----------------------------------------------------------------------------------------------------------------

def strict(schema):
    """What a strict output schema needs: every object closed, every property required."""
    if "properties" in schema:
        assert schema["additionalProperties"] is False and schema["required"] == list(schema["properties"])
        for value in schema["properties"].values():
            strict(value)
    if "items" in schema:
        strict(schema["items"])


@pytest.mark.parametrize("schema", [extract.SCHEMA, events.SCHEMA_V3])
def test_the_schemas_are_strict(schema):
    strict(schema)


def test_the_step_that_adds_the_columns_is_there():
    assert 25 in [number for number, _ in migrations.STEPS]


# --- evaluation ------------------------------------------------------------------------------------------------------------

def labels(**extra):
    return {"format": "radar-labels.v3", "articles": {"1": {"set": "test", "article_kind": "driver", "claims": [{
        "quote": STRIKE, "entities": [{"type": "commodity", "canonical": "copper"}], "effect": "supply_down", "countable": True,
        "direction": {"metric": "supply_volume", "change": "down"}, "event": "A"}]}}, **extra}


def test_the_gates_are_scored_from_labels_and_verdicts(db, monkeypatch, on, metals):
    post(db, 1, STRIKE)
    fake(monkeypatch, Model({STRIKE: answer(claim(STRIKE))}))
    run(db)
    open_ = evaluate.measure(db, labels(), NOW)
    assert (open_["unjudged"], open_["counted_precision"], open_["claim_recall"], open_["counted_signal_recall"]) == (1, None, 1, 1)
    assert "article 1 · c1 · copper" in "\n".join(evaluate.to_judge(db, labels()))
    right = labels(judgments=[{"article_id": 1, "claim_ref": "c1", "entity": "Copper", "verdict": "right"}])
    values = evaluate.measure(db, right, NOW)
    assert (values["counted_precision"], values["false_confirmed"], values["wrong_entity"], values["forced_class"]) == (1, 0, 0, 0)
    assert evaluate.to_judge(db, right) == []
    text = "\n".join(evaluate.lines(values))
    assert "Below 30: the gates can only fail" in text and "counted_precision: 1.00 (pass" in text
    assert "rejected_share: 0.00 (shown, not a criterion)" in text
    wrong = labels(judgments=[{"article_id": 1, "claim_ref": "c1", "entity": "copper", "verdict": "wrong_status"}])
    assert evaluate.measure(db, wrong, NOW)["false_confirmed"] == 1
    with pytest.raises(ValueError, match="unknown verdict"):
        evaluate.measure(db, labels(judgments=[{"article_id": 1, "claim_ref": "c1", "entity": "x", "verdict": "ok"}]), NOW)


def test_a_dev_article_is_never_scored(db, monkeypatch, on, metals):
    post(db, 1, STRIKE)
    fake(monkeypatch, Model({STRIKE: answer(claim(STRIKE))}))
    run(db)
    mine = labels()
    mine["articles"]["1"]["set"] = "dev"
    assert evaluate.measure(db, mine, NOW)["articles"] == 0


def test_the_frozen_rules_are_scored_on_and_off_without_a_call(db, monkeypatch, on, metals, tmp_path, capsys):
    mixed = "Nikel madeninde grev nedeniyle üretim durdu."
    post(db, 1, mixed)
    model = fake(monkeypatch, Model({mixed: answer(claim(mixed, subjects=[subject("copper", "Nikel")]))}))
    run(db)
    calls = len(model.calls)
    before = "\n".join(db.iterdump())
    lines_ = "\n".join(evaluate.compare_rules(db, labels(), view.cfg()["enrich"]))
    assert "1 more signal(s)" in lines_ and "mention_contradicts" in lines_ and "not decided" in lines_
    judged = labels(judgments=[{"article_id": 1, "claim_ref": "c1", "entity": "copper", "verdict": "wrong_entity"}])
    assert "mention_contradicts: wrong 1, right 0, unsure 0, not judged 0 → keep" in "\n".join(
        evaluate.compare_rules(db, judged, view.cfg()["enrich"]))
    path = tmp_path / "labels.json"
    path.write_text(json.dumps(judged, ensure_ascii=False), encoding="utf-8")
    assert cli.main(["enrich-eval", "--labels", str(path)]) == 0
    out = capsys.readouterr().out
    assert "Test articles scored: 1." in out and "Subscription use" in out
    assert len(model.calls) == calls and "\n".join(db.iterdump()) == before


def test_consumption_is_read_from_the_recorded_calls(db, monkeypatch, on, metals):
    post(db, 1, STRIKE)
    fake(monkeypatch, Model({STRIKE: answer(claim(STRIKE))}))
    run(db)
    mine = labels(usage_readings=[{"stage": 1, "before_percent": 30, "after_percent": 29}])
    values = evaluate.measure(db, labels(judgments=[{"article_id": 1, "claim_ref": "c1", "entity": "copper",
                                                     "verdict": "right"}]), NOW)
    out = "\n".join(evaluate.consumption(db, mine, values, NOW))
    assert "linking calls in one run, at most seen: 0 (pass" in out and "calls without a usable answer: 0.00 of 1" in out
    assert "tokens per right counted signal: 1500" in out and "projected use per 7 days" in out


def test_the_labels_template_is_readable():
    template = json.loads((Path(config.ROOT) / "docs" / "radar_eval" / "labels.template.json").read_text(encoding="utf-8"))
    assert evaluate.verdicts(template) and evaluate.scored(template)


# --- a part of a longer company name -----------------------------------------------------------------------------------------

UNIT = "Glencore Nickel sahasında grev nedeniyle nikel üretimi durdu."


def glencore_claim(db, monkeypatch, body, quote=None, n=1, title=None, mention="Glencore"):
    """A post whose model answer names only "Glencore", as mention and as canonical name."""
    quote = quote or body
    post(db, n, body, title=title)
    fake(monkeypatch, Model({body: answer(claim(quote, subjects=[subject("Glencore", mention, "company", "direct")]))}))
    run(db)
    return stored(db, n)[(n, "c1")]


@pytest.fixture
def parent(db):
    tag(db, "Glencore", "company", maps_to="GLEN", us=1)


@pytest.mark.parametrize("body, extra", [
    (UNIT, {}),
    ("Glencore Nickel'in sahasında grev nedeniyle nikel üretimi durdu.", {}),
    ("Glencore-Nickel sahasında grev nedeniyle nikel üretimi durdu.", {}),
    ("Glencore Nickel açıklama yaptı. Glencore sahasında grev nedeniyle üretim durdu.",                   # shorthand later on
     {"quote": "Glencore sahasında grev nedeniyle üretim durdu"}),
    ("Glencore sahasında grev nedeniyle üretim durdu.", {"title": "Glencore Nickel sahasında grev var"}),
])
def test_a_part_of_a_longer_name_never_becomes_the_parent(db, monkeypatch, on, parent, body, extra):
    found = glencore_claim(db, monkeypatch, body, **extra)
    [company] = found["subjects"]
    assert not evaluate.counted(found) and not any(r["status"] == "confirmed" for r in impacts.impacts([found]))
    assert company["key"] == "company:name:glencore-nickel" and found["reasons"] == ["company_longer_name"]
    [item] = mappings.pending([found])
    assert slugify(item["name"]) == "glencore-nickel-glencore" and item["escalate"]           # "Written = Given"


@pytest.mark.parametrize("body", [
    "Glencore sahasında grev nedeniyle üretim durdu.",
    "Glencore'un Kurgu sahasında grev nedeniyle üretim durdu.",
    "Glencore Şili'deki sahada grev nedeniyle üretimi durdurdu.",           # where, not a part of the name
    "Glencore CEO'su üretimin grev nedeniyle durduğunu açıkladı.",
    "Glencore Plc sahasında grev nedeniyle üretim durdu.",                  # only a legal word
    "Ancak İsviçreli Glencore sahasında grev nedeniyle üretim durdu.",
])
def test_the_parent_written_by_itself_is_still_the_parent(db, monkeypatch, on, parent, body):
    found = glencore_claim(db, monkeypatch, body)
    assert found["reasons"] == [] and found["subjects"][0]["key"] == "company:us:GLEN" and evaluate.counted(found)


def test_a_headline_in_title_case_names_no_longer_company(db, monkeypatch, on, parent):
    found = glencore_claim(db, monkeypatch, "Glencore sahasında grev nedeniyle üretim durdu.", title="Glencore Üretimi Durdurdu")
    assert found["reasons"] == [] and evaluate.counted(found)


# --- a correction of mine and the evaluation ---------------------------------------------------------------------------------

def glencore_labels(canonical):
    return {"articles": {"1": {"set": "test", "claims": [{
        "quote": UNIT, "entities": [{"type": "company", "canonical": canonical}], "countable": True,
        "direction": {"metric": "supply_volume", "change": "down"}}]}},
        "judgments": [{"article_id": 1, "claim_ref": "c1", "entity": canonical, "verdict": "right"}]}


@pytest.mark.parametrize("target, canonical", [("company:us:GLEN", "Glencore"),                  # it was the parent
                                               ("company:name:glencore-nickel", "Glencore Nickel")])
def test_a_correction_changes_the_next_evaluation_and_no_history(db, monkeypatch, on, parent, target, canonical, capsys):
    glencore_claim(db, monkeypatch, UNIT)
    mine = glencore_labels(canonical)
    history = lambda: rows(db, "SELECT * FROM radar_claims") + rows(db, "SELECT * FROM radar_enrichments") + rows(  # noqa: E731
        db, "SELECT * FROM radar_event_claims")
    before = history()
    first = evaluate.measure(db, mine, NOW)
    assert (first["counted_precision"], first["counted_signal_recall"]) == (None, 0)
    argv = ["enrich-map", "--kind", "company", "--name", "Glencore Nickel = Glencore"]
    assert cli.main(argv + ["--same", target]) == 0
    after = evaluate.measure(db, mine, NOW)
    assert (after["counted_precision"], after["counted_signal_recall"], after["unjudged"]) == (1, 1, 0)
    assert cli.main(argv + ["--reset"]) == 0
    assert evaluate.measure(db, mine, NOW) == first and history() == before
    capsys.readouterr()


def test_a_corrected_commodity_is_compared_as_what_it_is_now(db, monkeypatch, on, metals, capsys):
    sentence = "Bakır konsantresi üretimi grev nedeniyle durdu."
    post(db, 1, sentence)
    fake(monkeypatch, Model({sentence: answer(claim(sentence, subjects=[subject("copper concentrate", "Bakır konsantresi")]))}))
    run(db)
    mine = {"articles": {"1": {"set": "test", "claims": [{
        "quote": sentence, "entities": [{"type": "commodity", "canonical": "copper"}], "countable": True,
        "direction": {"metric": "supply_volume", "change": "down"}}]}}}
    assert evaluate.measure(db, mine, NOW)["counted_signal_recall"] == 0
    assert cli.main(["enrich-map", "--kind", "commodity", "--name", "copper concentrate", "--same", "commodity:copper"]) == 0
    assert evaluate.measure(db, mine, NOW)["counted_signal_recall"] == 1
    assert "article 1 · c1 · copper ·" in "\n".join(evaluate.to_judge(db, mine))          # judged under its new identity
    old = {**mine, "judgments": [{"article_id": 1, "claim_ref": "c1", "entity": "copper concentrate", "verdict": "wrong_entity"}]}
    assert evaluate.measure(db, old, NOW)["unjudged"] == 1                               # a verdict on the old one is not carried
    capsys.readouterr()
    assert cli.main(["enrich-replay"]) == 0
    assert "commodity:copper · price · supply · positive" in capsys.readouterr().out
