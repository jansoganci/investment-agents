"""extract.v4: the reported failures of meaning, each with a counterexample. Made-up posts and a fake model: what is tested is
what code does with an answer, never how well a model reads. No model, no network, a throwaway database."""

import json
from types import SimpleNamespace

import pytest

from shared import db as dbmod
from shared.db import migrations
from shared.radar import checks, enrich, evaluate, events, extract, impacts, mappings, replay, report, view
from shared.radar.digest import developments
from shared.radar.export_v2 import contract, project, sync
from tests.radar.export_v2.helpers import SECRET, claim as row_claim, enrichment, event, post as export_post
from tests.radar.export_v2.helpers import subject as row_subject
from tests.radar.helpers import NOW, tag
from tests.radar.test_enrich import Model, answer, claim, fake, on, post, rows, run, subject  # noqa: F401  (on: a fixture)


@pytest.fixture
def assets(db):
    for name, to in (("Bakır", "copper"), ("Nikel", "nickel"), ("Kobalt", "cobalt"), ("Çinko", "zinc"),
                     ("Alüminyum", "aluminium"), ("Benzin", "gasoline"), ("Petrol", "crude oil"), ("Kükürt", "sulphur")):
        tag(db, name, "commodity", maps_to=to)


def extracted(db, monkeypatch, body, *claims, n=1, kind="driver", title=None, day=26):
    """The stored claims of one post answered with these claims."""
    post(db, n, body, day=day, title=title)
    fake(monkeypatch, Model({body: answer(*claims, kind=kind)}))
    run(db)
    return report.claims(db, "c.article_id = ?", (n,))


def confirmed(*claims) -> dict:
    """{(entity, metric, basis, scope): direction} of the counted rows."""
    return {(r["entity"], r["metric"], r["basis"], r["scope"]): r["direction"] for r in impacts.impacts(list(claims))
            if r["status"] == "confirmed" and r["basis"] in impacts.COUNTED}


def entities(found) -> set:
    return {key[0] for key in found}


# --- 1. general spending is not the demand of a commodity ----------------------------------------------------------------

SPENDING = "Hanehalkı harcamaları ağustosta yüzde 4 arttı, benzin satışları da öne çıktı."


def spending(**changes):
    base = dict(effect="demand_up", change="up", metric="demand_volume", cause=None, anchor=None,
                measure="household spending", subjects=[subject("gasoline", "benzin", affects="exposed")])
    return claim(SPENDING, **{**base, **changes})


def test_a_commodity_that_is_only_exposed_gets_a_hypothesis_and_no_count(db, monkeypatch, on, assets):
    [found] = extracted(db, monkeypatch, SPENDING, spending())
    assert confirmed(found) == {}
    assert impacts.price_signals(impacts.impacts([found])) == {"commodity:gasoline": {"hypothesis": "positive"}}
    assert developments._commodities(found) == [] and developments._driver(found) is not None
    assert not evaluate.counted(found)


def test_demand_the_post_says_of_the_commodity_still_counts(db, monkeypatch, on, assets):
    body = "Benzin talebi ağustosta yüzde 4 arttı."
    [found] = extracted(db, monkeypatch, body, claim(body, effect="demand_up", change="up", metric="demand_volume", cause=None,
                                                     subjects=[subject("gasoline", "Benzin")]))
    assert confirmed(found) == {("commodity:gasoline", "demand_volume", "reported", None): "positive",
                                ("commodity:gasoline", "price", "rule", None): "positive"}


def test_a_commodity_that_is_only_named_gets_nothing(db, monkeypatch, on, assets):
    [found] = extracted(db, monkeypatch, SPENDING, spending(subjects=[subject("gasoline", "benzin", affects="context")]))
    assert impacts.impacts([found]) == [] and developments._commodities(found) == []


# --- 2. continued, resumed and stopped ----------------------------------------------------------------------------------

def oil(db, monkeypatch, body, movement, effect, n=1):
    [found] = extracted(db, monkeypatch, body, claim(body, effect=effect, movement=movement, cause=None,
                                                     subjects=[subject("crude oil", "petrol")]), n=n)
    return found


def test_exports_that_continue_are_not_more_supply(db, monkeypatch, on, assets):
    found = oil(db, monkeypatch, "Ülkenin petrol ihracatı yaptırımlara rağmen sürdü.", "continues", "supply_up")
    assert found["effect"] == "none" and found["change"] == "unchanged" and "effect_without_change" in found["reasons"]
    assert confirmed(found) == {("commodity:crude oil", "supply_volume", "reported", None): "neutral"}


@pytest.mark.parametrize("body, movement, effect, pressure", [
    ("Sahadan petrol ihracatı bir ay aradan sonra yeniden başladı.", "resumes", "supply_up", "negative"),
    ("Sahadan petrol ihracatı saldırının ardından durdu.", "stops", "supply_down", "positive"),
])
def test_a_resumption_and_an_interruption_do_move_supply(db, monkeypatch, on, assets, body, movement, effect, pressure):
    found = oil(db, monkeypatch, body, movement, effect)
    assert found["reasons"] == []
    assert confirmed(found)[("commodity:crude oil", "price", "rule", None)] == pressure


def test_a_movement_against_its_effect_is_still_refused(db, monkeypatch, on, assets):
    found = oil(db, monkeypatch, "Sahadan petrol ihracatı saldırının ardından durdu.", "stops", "supply_up")
    assert "effect_change_mismatch" in found["reasons"] and confirmed(found) == {}


# --- 3. a product is not the whole asset --------------------------------------------------------------------------------

def stock(body, product, **changes):
    base = dict(effect="inventory_down", metric="inventory", change="down", cause=None, product=product,
                subjects=[subject("aluminium", "Alüminyum")])
    return claim(body, **{**base, **changes})


def test_a_narrower_product_is_kept_and_not_counted_for_the_asset(db, monkeypatch, on, assets):
    body = "Alüminyum billet stokları geçen haftaya göre azaldı."
    [found] = extracted(db, monkeypatch, body, stock(body, "aluminium billet", compared_to="previous_period"))
    assert found["verdict"] == "accepted" and confirmed(found) == {}
    assert {(r["status"], r["scope"]) for r in impacts.impacts([found])} == {
        ("narrow", "aluminium billet · vs previous period")}
    assert developments._driver(found) is None and not mappings.matters(found, found["subjects"][0])


@pytest.mark.parametrize("product", [None, "aluminium", "Aluminum"])
def test_the_asset_itself_is_not_a_narrower_product(db, monkeypatch, on, assets, product):
    body = "Alüminyum stokları geçen haftaya göre azaldı."
    [found] = extracted(db, monkeypatch, body, stock(body, product))
    assert found["product"] is None
    assert confirmed(found)[("commodity:aluminium", "price", "rule", None)] == "positive"


# --- 4. what is said of one asset is not said of its neighbours ---------------------------------------------------------

def test_a_change_of_one_asset_does_not_reach_the_others_in_the_claim(db, monkeypatch, on, assets):
    body = "Nikel için maliyet desteği zayıfladı; kobalt ve kükürt de aynı zincirde."
    [found] = extracted(db, monkeypatch, body, claim(
        body, effect="input_cost_down", metric="input_cost", change="down", cause=None, measure="nickel cost support",
        subjects=[subject("nickel", "Nikel"), subject("cobalt", "kobalt", affects="exposed"),
                  subject("sulphur", "kükürt", affects="context")]))
    assert entities(confirmed(found)) == {"commodity:nickel"}


def test_one_change_said_of_several_assets_counts_for_each(db, monkeypatch, on, assets):
    body = "Bakır, çinko ve nikel fiyatları Londra'da geriledi."
    [found] = extracted(db, monkeypatch, body, claim(
        body, kind="observation", effect="none", cause=None, metric="price", change="down",
        subjects=[subject("copper", "Bakır"), subject("zinc", "çinko"), subject("nickel", "nikel")]), kind="price_only")
    assert entities(confirmed(found)) == {"commodity:copper", "commodity:zinc", "commodity:nickel"}


# --- 5. markets and comparison periods are not put together -------------------------------------------------------------

CHINA = "Çin'de alüminyum talebi ağustosta azaldı."
INDIA = "Hindistan'da alüminyum talebi ağustosta arttı."


def demand(quote, ref, change, market=None, compared_to=None, words=None):
    return claim(quote, ref=ref, effect=f"demand_{change}", metric="demand_volume", change=change, cause=None, market=market,
                 compared_to=compared_to, compared_words=words, subjects=[subject("aluminium", "alüminyum")])


def pressure(found):
    return sorted((r["scope"], r["direction"]) for r in impacts.impacts(found)
                  if r["basis"] == "rule" and r["entity"] == "commodity:aluminium")


def test_two_markets_that_disagree_stay_two_rows(db, monkeypatch, on, assets):
    found = extracted(db, monkeypatch, f"{CHINA} {INDIA}", demand(CHINA, "c1", "down", "China"),
                      demand(INDIA, "c2", "up", "India"))
    assert pressure(found) == [("china", "negative"), ("india", "positive")]
    assert impacts.price_signals(impacts.impacts(found)) == {
        "commodity:aluminium @ china": {"demand_pressure": "negative"},
        "commodity:aluminium @ india": {"demand_pressure": "positive"}}
    assert developments._opposed(found) == set()
    groups = {(r["entity"], r["scope"]) for r in impacts.impacts(found) if r["basis"] == "hypothesis"}
    assert ("group:producers:aluminium", "china") in groups


def test_one_market_pushed_both_ways_is_still_mixed(db, monkeypatch, on, assets):
    found = extracted(db, monkeypatch, f"{CHINA} {INDIA}", demand(CHINA, "c1", "down", "China"),
                      demand(INDIA, "c2", "up", "China"))
    assert pressure(found) == [("china", "mixed")]
    assert developments._opposed(found) == {("aluminium", "china", None)}


def test_markets_that_agree_need_no_split(db, monkeypatch, on, assets):
    also = "Çin'de alüminyum talebi eylülde arttı."
    found = extracted(db, monkeypatch, f"{also} {INDIA}", demand(also, "c1", "up", "China"),
                      demand(INDIA, "c2", "up", "India"))
    assert pressure(found) == [(None, "positive")]


def test_two_comparisons_that_disagree_stay_two_rows(db, monkeypatch, on, assets):
    month = "Alüminyum talebi bir önceki aya göre azaldı."
    year = "Alüminyum talebi geçen yılın aynı ayına göre arttı."
    found = extracted(db, monkeypatch, f"{month} {year}",
                      claim(month, effect="demand_down", metric="demand_volume", change="down", cause=None,
                            compared_to="previous_month", compared_words="bir önceki aya göre",
                            subjects=[subject("aluminium", "Alüminyum")]),
                      claim(year, ref="c2", effect="demand_up", metric="demand_volume", change="up", cause=None,
                            compared_to="year_earlier", compared_words="geçen yılın aynı ayına göre",
                            subjects=[subject("aluminium", "Alüminyum")]))
    assert pressure(found) == [("vs previous month", "negative"), ("vs year earlier", "positive")]


# --- 6. a done change beside a plan -------------------------------------------------------------------------------------

MIXED_TENSE = "Kurgu ocağı bakır üretimini geçen ay durdurdu, yeni hattı gelecek yıl açacak."


def test_the_clause_of_a_done_change_is_not_read_as_a_forecast(db, monkeypatch, on, assets):
    done = "Kurgu ocağı bakır üretimini geçen ay durdurdu"
    later = "yeni hattı gelecek yıl açacak."
    first, second = extracted(db, monkeypatch, MIXED_TENSE, claim(done, movement="stops"), claim(
        later, ref="c2", state="planned", movement="resumes", effect="supply_up",
        subjects=[subject("copper", "bakır", context=MIXED_TENSE)]))
    assert impacts.status(first) == "confirmed" and first["reasons"] == []
    assert impacts.status(second) == "planned" and not evaluate.counted(second)


def test_a_forecast_is_still_a_forecast(db, monkeypatch, on, assets):
    body = "Bakır üretiminin gelecek yıl yüzde 3 azalacağı bekleniyor."
    [found] = extracted(db, monkeypatch, body, claim(body))          # answered as a done fact: the frozen wording catches it
    assert impacts.status(found) == "forecast" and not evaluate.counted(found)


# --- 7. a company and its mine ------------------------------------------------------------------------------------------

@pytest.fixture
def parent(db):
    tag(db, "Glencore", "company", maps_to="GLEN", us=1)


def site_claim(db, monkeypatch, body, name, mention, anchor, **extra):
    [found] = extracted(db, monkeypatch, body, claim(body, anchor=anchor, subjects=[
        subject(name, mention, "company", "direct"), subject("nickel", "nikel")]), **extra)
    return found["subjects"][0], found["reasons"]


def test_the_mine_after_a_company_name_does_not_make_another_company(db, monkeypatch, on, assets, parent):
    found, reasons = site_claim(db, monkeypatch, "Glencore Koniambo madeninde nikel üretimi durdu.", "Glencore", "Glencore",
                                "Koniambo")
    assert found["key"] == "company:us:GLEN" and found["counted"] is True and "company_longer_name" not in reasons


def test_a_longer_company_name_is_still_not_the_parent(db, monkeypatch, on, assets, parent):
    found, reasons = site_claim(db, monkeypatch, "Glencore Nickel sahasında nikel üretimi durdu.", "Glencore", "Glencore",
                                "Koniambo")
    assert found["key"] == "company:name:glencore-nickel" and reasons == ["company_longer_name"]


def test_a_site_that_carries_the_company_name_cannot_free_the_parent(db, monkeypatch, on, assets, parent):
    found, reasons = site_claim(db, monkeypatch, "Glencore Nickel sahasında nikel üretimi durdu.", "Glencore", "Glencore",
                                "Glencore Nickel")
    assert found["key"] == "company:name:glencore-nickel" and reasons == ["company_longer_name"]


def test_a_company_and_its_mine_put_together_are_not_counted(db, monkeypatch, on, assets, parent):
    found, reasons = site_claim(db, monkeypatch, "Glencore Koniambo sahasında nikel üretimi durdu.", "Glencore Koniambo",
                                "Glencore Koniambo", "Koniambo")
    assert found["counted"] is False and found["pending"] == "facility_in_name"
    assert reasons == ["company_includes_facility"]


def test_a_company_named_after_its_site_is_a_company(db, monkeypatch, on, assets, parent):
    found, reasons = site_claim(db, monkeypatch, "Koniambo Nickel sahasında nikel üretimi durdu.", "Koniambo Nickel",
                                "Koniambo Nickel", "Koniambo")
    assert found["counted"] is True and reasons == []


# --- 8. one policy, two reports -----------------------------------------------------------------------------------------

FIRST = "Çin batarya kapasitesine yeni sınır getiren kuralı yayımladı."
SECOND = "Pekin yönetimi pil fabrikalarında aşırı yatırımı frenleyecek düzenlemeyi duyurdu."


def policy(quote, **changes):
    base = dict(kind="driver", effect="none", metric=None, change=None, cause="regulation_trade", anchor=None, country="China",
                subjects=[subject("china", "Çin", "region", "subject")])
    return claim(quote, **{**base, **changes})


def two_reports(db, monkeypatch, second, link="same_report"):
    post(db, 1, FIRST, day=25)
    post(db, 2, SECOND, day=26)
    model = Model({FIRST: answer(policy(FIRST)), SECOND: answer(second)}, link=link)
    fake(monkeypatch, model)
    run(db)
    return model, len(events.memberships(db))


def test_two_reports_of_one_policy_are_put_to_the_model_and_can_join(db, monkeypatch, on):
    model, count = two_reports(db, monkeypatch, policy(SECOND, cause="capacity", subjects=[]))
    assert len(model.links) == 1 and count == 1


def test_the_model_can_keep_them_apart(db, monkeypatch, on):
    model, count = two_reports(db, monkeypatch, policy(SECOND, subjects=[]), link="different")
    assert len(model.links) == 1 and count == 2


@pytest.mark.parametrize("change", [{"country": "India"}, {"cause": "weather"}])
def test_another_country_or_no_policy_is_not_even_asked(db, monkeypatch, on, change):
    model, count = two_reports(db, monkeypatch, policy(SECOND, subjects=[], **change))
    assert model.links == [] and count == 2


# --- 9. who only reports ------------------------------------------------------------------------------------------------

REPORT = "Uydurma Ajansı'na göre boğazdan petrol akışı saldırıdan sonra durdu."


def reported_by(source_class, canonical="Uydurma Ajansı"):
    return claim(REPORT, movement="stops", source_name="Uydurma Ajansı", source_class=source_class,
                 subjects=[subject(canonical, "Uydurma Ajansı", "company", "direct"), subject("crude oil", "petrol")])


@pytest.mark.parametrize("canonical", ["Uydurma Ajansı", "Uydurma Agency"])           # named as written, or in English
def test_the_institution_that_only_reports_is_not_what_changed(db, monkeypatch, on, assets, canonical):
    [found] = extracted(db, monkeypatch, REPORT, reported_by("secondary", canonical))
    assert found["subjects"][0]["role"] == "source_analyst"
    assert entities(confirmed(found)) == {"commodity:crude oil"}


def test_a_company_speaking_about_itself_stays_the_subject(db, monkeypatch, on, assets):
    [found] = extracted(db, monkeypatch, REPORT, reported_by("primary"))
    assert found["subjects"][0]["role"] == "direct" and len(entities(confirmed(found))) == 2


# --- 10. the asset named a paragraph earlier ----------------------------------------------------------------------------

NAMED = "Nikel piyasasında gözler Endonezya'da."
HALT = "Sahada üretim grev nedeniyle durdu."


def halted(context=NAMED, kind="commodity", canonical="nickel", mention="Nikel"):
    return claim(HALT, movement="stops", subjects=[subject(canonical, mention, kind, context=context)])


def test_an_earlier_paragraph_can_carry_the_commodity(db, monkeypatch, on, assets):
    [found] = extracted(db, monkeypatch, f"{NAMED}\nİşçiler salı günü ocağa girmedi.\n{HALT}", halted())
    assert found["subjects"][0]["evidence"] == "topic" and found["verdict"] == "accepted"
    assert confirmed(found)[("commodity:nickel", "price", "rule", None)] == "positive"


@pytest.mark.parametrize("body, kind, reason", [
    (f"{NAMED}\nBakır tarafında ise fiyat yatay.\n{HALT}", "driver", "reference_competing"),   # another one in between
    (f"Bakır fiyatı yatay.\n{NAMED}\n{HALT}", "driver", "reference_competing"),   # nothing points: the whole post counts
    (f"{NAMED}\n{HALT}", "bulletin", "mention_not_local"),                        # unrelated items
    (f"{HALT}\n{NAMED}", "driver", "mention_not_local"),                          # named only later: the next subject
])
def test_an_implicit_subject_is_refused_when_something_else_could_be_meant(db, monkeypatch, on, assets, body, kind, reason):
    [found] = extracted(db, monkeypatch, body, halted(), kind=kind)
    assert found["subjects"][0]["evidence"] is None and reason in found["reasons"] and confirmed(found) == {}


# --- coreference, implicit subject, inference and abstention ------------------------------------------------------------

POINTS = "Metalin üretimi sahada grev nedeniyle durdu."
FAR = "\n".join(["Sendika görüşmelere dönmedi."] * 12)


def pointing(context=NAMED, refers="Metalin", quote=POINTS, canonical="nickel", mention="Nikel", kind="commodity", **more):
    return claim(quote, movement="stops", subjects=[subject(canonical, mention, kind, context=context, refers=refers, **more)])


def test_words_that_point_back_reach_across_any_distance(db, monkeypatch, on, assets):
    [found] = extracted(db, monkeypatch, f"{NAMED}\n{FAR}\n{POINTS}", pointing())
    assert (found["subjects"][0]["evidence"], found["subjects"][0]["reference"]) == ("topic", "coreference")
    assert confirmed(found)[("commodity:nickel", "price", "rule", None)] == "positive"


def test_the_nearest_name_wins_only_when_nothing_else_stands_between(db, monkeypatch, on, assets):
    earlier = "Bakır fiyatı yatay."
    [found] = extracted(db, monkeypatch, f"{earlier}\n{NAMED}\n{POINTS}", pointing())
    assert found["subjects"][0]["reference"] == "coreference"      # copper is before the name, not between it and the pointer
    [other] = extracted(db, monkeypatch, f"{NAMED}\n{earlier}\n{POINTS}", pointing(), n=2)
    assert other["subjects"][0]["evidence"] is None and "reference_competing" in other["reasons"]


@pytest.mark.parametrize("refers", [None, "Bakırın"])          # no words, or words the passage does not have
def test_without_real_pointing_words_the_subject_is_implicit(db, monkeypatch, on, assets, refers):
    [found] = extracted(db, monkeypatch, f"{NAMED}\n{HALT}", pointing(quote=HALT, refers=refers))
    assert found["subjects"][0]["reference"] == "implicit"


def test_the_title_can_be_the_support(db, monkeypatch, on, assets):
    [found] = extracted(db, monkeypatch, HALT, pointing(context=None, refers=None, quote=HALT), title="Nikel piyasasında grev")
    assert (found["subjects"][0]["evidence"], found["subjects"][0]["reference"]) == ("topic", "implicit")


def test_words_that_point_to_a_place_cannot_be_a_metal(db, monkeypatch, on, assets):
    body = "Ülkede üretim grev nedeniyle durdu, Endonezya hükümeti açıkladı."
    named = "Nikel piyasasında gözler sahada."
    [found] = extracted(db, monkeypatch, f"{named}\n{body}", pointing(context=named, refers="Endonezya", quote=body))
    assert found["subjects"][0]["evidence"] is None and "reference_type" in found["reasons"]


def test_an_abstention_is_kept_and_asked_of_nobody(db, monkeypatch, on, assets):
    [found] = extracted(db, monkeypatch, f"{NAMED}\n{POINTS}", pointing(affects="unclear"))
    [kept] = found["subjects"]
    assert (kept["affects"], kept["evidence"], found["verdict"]) == ("unclear", None, "accepted")
    assert impacts.impacts([found]) == [] or {r["status"] for r in impacts.impacts([found])} == {"unsupported"}
    assert not mappings.matters(found, kept) and "(unresolved)" in "\n".join(report._claim_lines(found))


COMPANY = "Kurgu Madencilik yeni yatırımını anlattı."
THEIRS = "Şirket sahada üretimi grev nedeniyle durdurdu."


def company(body_quote=THEIRS, refers="Şirket"):
    return claim(body_quote, movement="stops", source_name=None, subjects=[
        subject("Kurgu Madencilik", "Kurgu Madencilik", "company", "direct", context=COMPANY, refers=refers)])


def test_a_company_is_carried_while_no_other_company_could_be_meant(db, monkeypatch, on):
    [found] = extracted(db, monkeypatch, f"{COMPANY}\n{FAR}\n{THEIRS}", company())
    assert found["subjects"][0]["reference"] == "coreference"


def test_a_second_company_in_between_stops_it(db, monkeypatch, on):
    tag(db, "Uydurma Metal", "company", maps_to="UYD", us=1)
    [found] = extracted(db, monkeypatch, f"{COMPANY}\nUydurma Metal de görüş bildirdi.\n{THEIRS}", company())
    assert found["subjects"][0]["evidence"] is None and "reference_competing" in found["reasons"]


# --- a subtype, an input, a derivative ----------------------------------------------------------------------------------

@pytest.mark.parametrize("relation", extract.PRODUCT_RELATIONS)
@pytest.mark.parametrize("changes", [{}, {"attribution": "forecast", "state": "forecast"}, {"reading": "inferred"}])
def test_nothing_about_a_product_reaches_the_asset(db, monkeypatch, on, assets, relation, changes):
    body = "Alüminyum billet stokları geçen haftaya göre azaldı."
    [found] = extracted(db, monkeypatch, body, stock(body, "aluminium billet", product_relation=relation, **changes))
    rows_ = impacts.impacts([found])
    assert found["product_relation"] == relation
    assert impacts.price_signals(rows_) == {} and not any(r["entity"].startswith("group:") for r in rows_)
    assert f"aluminium billet ({relation})" in "\n".join(report._claim_lines(found))


def test_an_exposed_asset_of_a_product_claim_gets_no_inference(db, monkeypatch, on, assets):
    body = "Alüminyum billet stokları geçen haftaya göre azaldı."
    [found] = extracted(db, monkeypatch, body, stock(body, "aluminium billet", subjects=[
        subject("aluminium", "Alüminyum", affects="exposed")]))
    assert impacts.price_signals(impacts.impacts([found])) == {}


def test_two_grades_of_one_post_are_not_joined_by_code(db, monkeypatch, on, assets):
    whole, part = "Çin'de alüminyum stokları azaldı.", "Çin'de alüminyum billet stokları azaldı."
    found = extracted(db, monkeypatch, f"{whole} {part}",
                      stock(whole, None, ref="c1"), stock(part, "aluminium billet", ref="c2"))
    profiles = [events._profile({**c, "reasons": json.dumps(c["reasons"]), "published_at": None,
                                 "article_saved": "2026-12-26T06:00:00Z", "article_kind": "driver"}) for c in found]
    assert not events._same_in_post(*profiles)


def test_the_digest_keeps_a_product_and_a_period_apart(db, monkeypatch, on, assets):
    body = "Alüminyum billet stokları geçen haftaya göre azaldı."
    [found] = extracted(db, monkeypatch, body, stock(body, "aluminium billet", product_relation="subtype"))
    assert "aluminium billet" in developments._why(found, [found])
    assert any("ana emtiaya taşınmaz" in d for d in developments._doubts(found, [found], {"x"}))
    month = {**found, "product": None, "effect": "demand_down", "metric": "demand_volume", "compared_to": "previous_period"}
    year = {**month, "effect": "demand_up", "compared_to": "year_earlier"}
    assert developments._opposed([month, year]) == set()


# --- versions -----------------------------------------------------------------------------------------------------------

def as_v3(item: dict) -> dict:
    """The same claim as a model answered it under extract.v3."""
    item = {**item, "change": {v: k for k, v in (("down", "falls"), ("up", "rises"))}.get(item["movement"], "down")}
    item["subjects"] = [{k: v for k, v in s.items() if k not in ("affects", "refers_by")} for s in item["subjects"]]
    return {name: item[name] for name in extract.ARTICLE_SCHEMAS[3]["properties"]["claims"]["items"]["properties"]}


def test_the_new_fields_are_stored_and_the_change_is_derived(db, monkeypatch, on, assets):
    body = "Alüminyum billet stokları azaldı."
    [found] = extracted(db, monkeypatch, body, stock(body, "aluminium billet", measure="aluminium billet inventory",
                                                     market="China"))
    assert (found["measure"], found["movement"], found["change"], found["product"], found["market"]) == (
        "aluminium billet inventory", "falls", "down", "aluminium billet", "China")
    text = "\n".join(report._claim_lines(found))
    assert "aluminium billet inventory · falls · aluminium billet · china" in text


def test_a_stored_v3_answer_is_read_and_judged_as_before(db, monkeypatch, on, assets):
    body = "Bakır madeninde grev nedeniyle üretim durdu."
    post(db, 1, body)
    row = db.execute("SELECT id, title, full_text, published_at, created_at, tags, text_missing, companies FROM articles").fetchone()
    item = enrich.prepare(row, view.cfg()["enrich"]["max_input_chars"])
    old = {"article": 1, "article_kind": "driver", "claims": [as_v3(claim(body))]}
    db.execute("INSERT INTO radar_enrichments (article_id, input_hash, prompt_version, schema_version, status, article_kind, "
               "answer, created_at) VALUES (1, ?, 3, 3, 'ok', 'driver', ?, '2026-12-27T10:00:00Z')",
               (item["hash"], json.dumps(old, ensure_ascii=False)))
    db.commit()
    target = __import__("sqlite3").connect(":memory:")
    built = replay.rebuild(db, target, view.cfg()["enrich"])
    [found] = report.claims(target)
    target.close()
    assert built.skipped == [] and found["movement"] is None and found["product"] is None
    assert "affects" not in found["subjects"][0]
    assert {(r["entity"], r["basis"], r["status"]) for r in impacts.impacts([found]) if r["basis"] == "rule"} == {
        ("commodity:copper", "rule", "confirmed")}


def test_the_prompt_asks_for_every_field_the_schema_needs():
    claim_schema = extract.ARTICLE_SCHEMA["properties"]["claims"]["items"]
    for name in (*claim_schema["properties"], *claim_schema["properties"]["subjects"]["items"]["properties"]):
        assert name in extract.SYSTEM, name
    assert (extract.PROMPT_VERSION, extract.SCHEMA_VERSION, impacts.RULES_VERSION) == (4, 4, 4)


# --- radar.v2 keeps its contract ----------------------------------------------------------------------------------------

def test_the_export_stays_radar_v2_and_lets_no_new_text_out(db):
    n = export_post(db, 1)
    v4 = dict(reading="stated", development="d1", movement="falls", measure=f"{SECRET}-MEASURE", compared_to=None)
    ids = enrichment(
        db, n,
        row_claim(effect="demand_down", metric="demand_volume", market="China", **v4),
        row_claim(effect="demand_up", metric="demand_volume", change="up", market="India", **v4),
        row_claim(effect="inventory_down", metric="inventory", product=f"{SECRET}-PRODUCT", **v4),
        row_claim(subjects=[{**row_subject("commodity:nickel"), "affects": "exposed"}], **v4),
        prompt=4, schema=4)
    event(db, 1, n, *ids)
    found = sync.projection(NOW, None)
    [record] = found.events.values()
    contract.check_event(record)
    assert SECRET not in json.dumps([found.events, found.analyses, found.health])
    signals = {(s["family"], s["entity"], s["direction"]) for s in record["signals"]}
    assert {("demand_pressure", "commodity:copper", "negative"),
            ("demand_pressure", "commodity:copper", "positive")} <= signals
    assert not any(s["family"] == "inventory_pressure" for s in record["signals"])        # a narrower product
    assert {f for f, entity, _ in signals if entity == "commodity:nickel"} == {"hypothesis"}
    assert [tuple(c) for c in record["claims"]] == [contract.CLAIM_FIELDS] * 4
    flags = sorted(tuple(f for f in c["flags"] if f.startswith("scope_")) for c in record["claims"])
    assert flags == [(), ("scope_market_china",), ("scope_market_india",), ("scope_subtype",)]


def test_a_database_from_before_step_27_still_exports(env):
    dbmod.config.db_path().parent.mkdir(parents=True, exist_ok=True)
    conn = dbmod._open(dbmod.config.db_path())
    dbmod.upgrade(conn, steps=migrations.STEPS[:26])
    n = export_post(conn, 1)
    ids = enrichment(conn, n, row_claim(), prompt=3, schema=3)
    event(conn, 1, n, *ids)
    conn.close()
    [record] = sync.projection(NOW, None).events.values()
    contract.check_event(record)
    assert ("supply_pressure", "commodity:copper") in {(s["family"], s["entity"]) for s in record["signals"]}


def test_an_exposed_row_is_never_high_confidence(db, monkeypatch, on, assets):
    [found] = extracted(db, monkeypatch, SPENDING, spending())
    assert {r["confidence"] for r in impacts.impacts([found])} == {"low"}


def test_a_product_does_not_hide_an_open_company_name(db, monkeypatch, on, assets, parent):
    body = "Glencore Koniambo sahasında billet üretimi durdu."
    [found] = extracted(db, monkeypatch, body, claim(body, anchor="Koniambo", product="nickel billet", subjects=[
        subject("Glencore Koniambo", "Glencore Koniambo", "company", "direct")]))
    assert mappings.matters(found, found["subjects"][0])


@pytest.mark.parametrize("fields, flags", [
    ({"product": "x", "product_relation": "derivative"}, ["scope_derivative"]),
    ({"market": " China "}, ["scope_market_china"]),
    ({"market": f"{SECRET} basin"}, ["scope_market_other"]),                  # free text never leaves
    ({"market": "global", "compared_to": "other"}, []),
    ({"compared_to": "year_earlier"}, ["scope_vs_year_earlier"]),
])
def test_the_scope_of_a_claim_travels_as_fixed_flags(fields, flags):
    assert project._scope_flags(fields) == flags


def test_a_place_inside_a_longer_pointer_is_not_the_wrong_kind(db, monkeypatch, on, assets):
    body = "Endonezya'daki sahada üretim grev nedeniyle durdu."
    named = "Nikel piyasasında gözler sahada."
    [found] = extracted(db, monkeypatch, f"{named}\n{body}",
                        pointing(context=named, refers="Endonezya'daki sahada", quote=body))
    assert found["subjects"][0]["reference"] == "coreference"


def test_an_agency_that_only_reports_is_no_rival_company(db, monkeypatch, on):
    tag(db, "Uydurma Ajansı", "company", maps_to="UYA", us=1)
    body = f"{COMPANY}\nUydurma Ajansı bunu aktardı.\n{THEIRS}"
    reported = claim("Uydurma Ajansı bunu aktardı.", ref="c2", kind="statement", effect="none", source_name="Uydurma Ajansı",
                     source_class="secondary", subjects=[subject("Uydurma Ajansı", "Uydurma Ajansı", "company",
                                                                 "source_analyst")])
    found = extracted(db, monkeypatch, body, company(), reported)
    assert found[0]["subjects"][0]["reference"] == "coreference"


# --- comparisons of different lengths ----------------------------------------------------------------------------------

LENGTHS = [("previous_day", "güne", "önceki güne göre"), ("previous_week", "haftaya", "önceki haftaya göre"),
           ("previous_month", "aya", "önceki aya göre"), ("previous_quarter", "çeyreğe", "önceki çeyreğe göre"),
           ("year_earlier", "yıla", "geçen yıla göre")]


def said(word):
    return f"geçen {word} göre"


def digest_signals(db):
    found = developments.Findings()
    developments._signals(db, None, [SimpleNamespace(id=1)], found)
    return found


def moved(quote, ref, value, compared_to, words=None):
    return claim(quote, ref=ref, kind="observation", effect="none", cause=None, metric="price", change="up", anchor=None,
                 value_text=value, compared_to=compared_to, compared_words=words, subjects=[subject("aluminium", "Alüminyum")])


def wanted(quote, ref, change, compared_to, words=None, name="Alüminyum", canonical="aluminium"):
    return claim(quote, ref=ref, effect=f"demand_{change}", metric="demand_volume", change=change, cause=None,
                 compared_to=compared_to, compared_words=words, subjects=[subject(canonical, name)])


def test_the_digest_keeps_the_price_moves_of_every_length_apart(db, monkeypatch, on, assets):
    quotes = [f"Alüminyum fiyatı {said(word)} yüzde {n} arttı." for n, (_, word, _) in enumerate(LENGTHS, 2)]
    extracted(db, monkeypatch, " ".join(quotes), *(
        moved(quote, f"c{n}", f"yüzde {n}", compared, said(word))
        for n, (quote, (compared, word, _)) in enumerate(zip(quotes, LENGTHS), 2)))
    assert {name: value for name, _, value, _ in digest_signals(db).moves} == {
        f"Alüminyum ({label})": f"yüzde {n}" for n, (_, _, label) in enumerate(LENGTHS, 2)}


def test_the_digest_keeps_the_pressure_of_two_lengths_apart(db, monkeypatch, on, assets):
    week = f"Alüminyum talebi {said('haftaya')} azaldı."
    month = f"Alüminyum talebi {said('aya')} arttı."
    plain = "Bakır talebi de ağustosta arttı."
    extracted(db, monkeypatch, f"{week} {month} {plain}", wanted(week, "c1", "down", "previous_week", said("haftaya")),
              wanted(month, "c2", "up", "previous_month", said("aya")), wanted(plain, "c3", "up", None, None, "Bakır", "copper"))
    found = digest_signals(db)
    assert {name: columns["demand"][0] for name, columns in found.pressure} == {      # never "both ways" of one label
        "Alüminyum (önceki haftaya göre)": "↓", "Alüminyum (önceki aya göre)": "↑", "Bakır": "↑"}
    assert ("Alüminyum (önceki aya göre)", "↑") in found.hypotheses


def test_a_period_of_unknown_length_overwrites_and_opposes_nothing(db, monkeypatch, on, assets):
    first = "Alüminyum fiyatı önceki döneme göre yüzde 2 arttı."
    second = "Alüminyum fiyatı önceki döneme göre yüzde 9 arttı."
    fell = "Alüminyum talebi önceki döneme göre azaldı."
    rose = "Alüminyum talebi önceki döneme göre arttı."
    stored = extracted(db, monkeypatch, f"{first} {second} {fell} {rose}", moved(first, "c1", "yüzde 2", "previous_period"),
                       moved(second, "c2", "yüzde 9", "previous_period"), wanted(fell, "c3", "down", "previous_period"),
                       wanted(rose, "c4", "up", "previous_period"))
    found = digest_signals(db)
    assert sorted(value for _, _, value, _ in found.moves) == ["yüzde 2", "yüzde 9"]
    assert sorted(columns["demand"][0] for _, columns in found.pressure) == ["↑", "↓"]       # two lines, not "↑↓"
    assert found.hypotheses == [] and developments._opposed([dict(c) for c in stored]) == set()
    rows = [r for r in impacts.impacts(stored) if r["basis"] == "rule"]
    assert sorted(r["direction"] for r in rows) == ["negative", "positive"]                  # never "mixed"


@pytest.mark.parametrize("compared, words, title, body, kept", [
    ("previous_week", "Haftalık", None, "Haftalık bazda bakır yükseldi, alüminyum ise yüzde 1 geriledi.", "previous_week"),
    ("previous_week", "haftalık", "Haftalık metal raporu", "Alüminyum ise yüzde 1 geriledi.", "previous_week"),
    ("previous_week", None, None, "Alüminyum ise yüzde 1 geriledi.", "previous_period"),
    ("previous_week", "haftalık", None, "Alüminyum ise yüzde 1 geriledi.", "previous_period"),       # not in the post
    ("previous_month", "aylık", None, "Aylık veriler açıklandı.\nAlüminyum ise yüzde 1 geriledi.", "previous_period"),
    ("year_earlier", "ay", None, "Alüminyum ayrıca yüzde 1 geriledi.", "previous_period"),            # not a whole word
])
def test_a_length_stands_only_on_words_of_the_passage_or_the_title(compared, words, title, body, kept):
    found = {"compared_to": compared, "compared_words": words, "quote": body.split("\n")[-1]}
    assert checks.compared(found, title, body)["compared_to"] == kept


@pytest.mark.parametrize("compared", [c for c, _, _ in LENGTHS] + ["previous_period"])
def test_each_length_travels_as_its_own_flag(compared):
    assert project._scope_flags({"compared_to": compared}) == [f"scope_vs_{compared}"]
    assert contract.FLAG.fullmatch(f"scope_vs_{compared}")
