"""Fields taken over by code, over made-up stored answers. No model is asked."""

import json

import pytest

from research_prototypes.radar import compare_fields as fields
from shared.radar import extract, view
from tests.radar.test_enrich import Model, answer, claim, copper, fake, on, post, run, subject  # noqa: F401  (fixtures)

STOCK = "Bakır stokları geçen haftaya göre belirgin biçimde arttı."
FAR = "Bakır piyasası sakin. Metalin üretimi ise geçen ay belirgin biçimde azaldı."
COAL = "Koklaşabilir kömür üretimi geçen ay belirgin biçimde azaldı."


def names(found):
    return {key[2:] for key in found}


PRESSURE = ("commodity:copper", "price", "inventory", "negative")
REPORTED = ("commodity:copper", "inventory", "reported", "positive")


def stock(**changes):
    return claim(STOCK, **{**dict(effect="inventory_up", metric="inventory", change="up", cause=None, anchor=None), **changes})


def test_a_pressure_lost_to_the_label_comes_back_when_code_sets_effect_and_kind(db, monkeypatch, on, copper):
    post(db, 1, STOCK)
    fake(monkeypatch, Model({STOCK: answer(stock(kind="figure", effect="none"))}))
    run(db)
    settings = view.cfg()["enrich"]
    now, _ = fields.signals(db, settings)
    only_effect, _ = fields.signals(db, settings, fields.effect)
    both, _ = fields.signals(db, settings, fields.driver)
    assert names(now) == names(only_effect) == {REPORTED}
    assert names(both) == {REPORTED, PRESSURE}


@pytest.mark.parametrize("movement, metric, wanted", [
    ("rises", "inventory", "inventory_up"), ("stops", "supply_volume", "supply_down"), ("resumes", "supply_volume", "supply_up"),
    ("continues", "supply_volume", "none"), ("unchanged", "inventory", "none"), ("falls", "price", "none"), ("rises", None, "none"),
    ("mixed", "demand_volume", "none"), (None, "demand_volume", "none")])
def test_the_effect_follows_from_metric_and_movement(movement, metric, wanted):
    one = {**claim(STOCK), "movement": movement, "metric": metric}
    fields.effect(one, "", "")
    assert one["effect"] == wanted


def test_code_finds_the_sentence_the_model_copied(db, monkeypatch, on, copper):
    quote = "Metalin üretimi ise geçen ay belirgin biçimde azaldı."
    asked = claim(quote, anchor=None, cause=None, subjects=[subject(mention="Bakır", context="Bakır piyasası sakin.", refers="Metalin")])
    post(db, 1, FAR)
    fake(monkeypatch, Model({FAR: answer(asked)}))
    run(db)
    settings = view.cfg()["enrich"]
    now, _ = fields.signals(db, settings)
    found, _ = fields.signals(db, settings, fields.context)
    assert now and names(found) == names(now)
    mine = json.loads(json.dumps(asked))
    mine["subjects"][0]["context_quote"] = "uydurma"
    fields.context(mine, "", FAR)
    assert mine["subjects"][0]["context_quote"] == "Bakır piyasası sakin."


def test_a_name_written_only_after_the_passage_is_not_carried_back():
    one = claim("Üretim geçen ay belirgin biçimde azaldı.", subjects=[subject(mention="Bakır")])
    fields.context(one, "Başlık", "Üretim geçen ay belirgin biçimde azaldı.\nBakır piyasası sakin.")
    assert one["subjects"][0]["context_quote"] is None


@pytest.mark.parametrize("text, wanted", [
    # the reviewed fault: the name stands in the passage's own paragraph, but only after it
    ("Üretim geçen ay belirgin biçimde azaldı. Bakır piyasası sakin.", None),
    ("Üretim geçen ay belirgin biçimde azaldı, Bakır ise sakin.", None),                      # … or later in its own sentence
    ("Bakır piyasası sakin. Üretim geçen ay belirgin biçimde azaldı. Bakır yükseldi.", "Bakır piyasası sakin."),
    ("Bakır pahalı. Bakır piyasası sakin. Üretim geçen ay belirgin biçimde azaldı.", "Bakır piyasası sakin."),
    ("Bakır sakin.\nÜretim geçen ay belirgin biçimde azaldı. Bakır yükseldi.", "Bakır sakin."),   # the paragraph above
    ("Bakırda ise Üretim geçen ay belirgin biçimde azaldı.", None),                            # not the whole word
    ("Bakır için Üretim geçen ay belirgin biçimde azaldı.", "Bakır için Üretim geçen ay belirgin biçimde azaldı."),
])
def test_only_a_name_written_before_the_passage_supports_it(text, wanted):
    one = claim("Üretim geçen ay belirgin biçimde azaldı", subjects=[subject(mention="Bakır")])
    fields.context(one, "Başlık", text)
    assert one["subjects"][0]["context_quote"] == wanted


def test_the_title_is_the_last_resort_and_a_long_sentence_is_cut_around_the_name():
    quote = "Üretim geçen ay belirgin biçimde azaldı"
    one = claim(quote, subjects=[subject(mention="Bakır")])
    fields.context(one, "Bakır haberleri", f"{quote}. Bakır yükseldi.")
    assert one["subjects"][0]["context_quote"] == "Bakır haberleri"
    text = "uzun söz " * 80 + "Bakır " + "uzun söz " * 80 + quote
    fields.context(one, "", text)
    found = one["subjects"][0]["context_quote"]
    assert len(found) <= extract.MAX_TEXT and "Bakır" in found and found in text


def test_every_rewritten_claim_still_fits_todays_schema():
    entry = {"article": 1, **answer(stock(), stock(attribution="allegation", state=None), stock(attribution="forecast", state="forecast"))}
    text = json.dumps(entry, ensure_ascii=False)
    for _, _, change in fields.VARIANTS:
        assert extract.stored(fields.rewritten(text, change, "Başlık", STOCK)) is not None


def test_the_report_reads_only_and_shows_verdicts(db, monkeypatch, on, copper):
    post(db, 1, STOCK)
    post(db, 2, COAL)
    fake(monkeypatch, Model({STOCK: answer(stock(kind="figure", effect="none")),
                             COAL: answer(claim(COAL, anchor=None, cause=None, subjects=[subject("coking coal", "Koklaşabilir kömür")]))}))
    run(db)
    before = db.total_changes
    labels = {"judgments": [{"article_id": 1, "claim_ref": "c1", "entity": "copper", "verdict": "right"},
                            {"article_id": 2, "claim_ref": "c1", "entity": "coking coal", "verdict": "wrong_scope"}]}
    said = "\n".join(fields.compare(db, view.cfg()["enrich"], labels))
    assert db.total_changes == before
    if hasattr(fields.wording, "_ADJECTIVE"):            # the forecast filter fix is a change of its own
        assert "forecast filter fix: before → after the adjective fix\n  signals 1 → 3 · gained 2, lost 0" in said
        assert "gained: right 0, wrong 2" in said and "[wrong_scope]" in said
        assert fields.wording._ADJECTIVE.search("koklaşabilir kömür")          # put back after the comparison
        signals = "3 → 4"
    else:
        assert "this copy of the code does not have it, so it is not compared" in said
        signals = "1 → 2"
    assert f"effect + kind: … and a claim with price pressure is a driver\n  signals {signals} · gained 1, lost 0" in said
    assert "gained: right 1, wrong 0" in said and "extract: 1 call(s), 2 article(s)" in said


def test_an_empty_database_says_so(db):
    assert fields.compare(db, view.cfg()["enrich"]) == ["No stored extract.v4 answer in this database: nothing to compare."]
