"""The deterministic quality rules on made-up Turkish sentences: names, movements, wording, signal status, events, failures and
the offline replay. No model, no network, a throwaway database."""

from datetime import timedelta

import pytest

from agents.eye.tags import SecList
from shared import clock
from shared.radar import __main__ as cli
from shared.radar import aliases, checks, enrich, events, executor as executors, impacts, replay, report, view, wording
from shared.radar.entities import Resolver
from tests.radar.helpers import NOW, article, radar_settings, tag
from tests.radar.test_enrich import Model, Subscription, answer, claim, fake, on, post, rows, run  # noqa: F401  (on: a fixture)


def named(kind, name, sentence, extra=()):
    return aliases.mentions(kind, name, aliases.words(sentence), set(extra))


@pytest.mark.parametrize("kind, name, sentence", [
    ("commodity", "copper", "Şili'de bakırda üretim düştü."),
    ("commodity", "natural gas", "Avrupa'da doğalgaz talebi arttı."),
    ("commodity", "gas", "Avrupa'da doğal gazın fiyatı yükseldi."),
    ("commodity", "oil", "Petrolün varili yükseldi."),
    ("commodity", "aluminum", "Alüminyum stokları geriledi."),
    ("commodity", "steel", "Çeliğin tonu pahalandı."),
    ("commodity", "electricity", "Elektriğin fiyatı yükseldi."),
    ("commodity", "LNG", "Sıvılaştırılmış doğal gaz sevkiyatı durdu."),
    ("commodity", "iron ore", "Demir cevherinde stok arttı."),
    ("commodity", "gold", "Altının ons fiyatı yükseldi."),
    ("commodity", "cotton", "Pamuğun fiyatı arttı."),
    ("commodity", "copper", "Copper stoku azaldı."),
    ("commodity", "LNG", "LNG'nin spot fiyatı yükseldi."),
    ("region", "China", "Çin'de talep zayıf."),
    ("region", "China", "Çinli izabeler üretimi kıstı."),
    ("region", "United States", "ABD yeni vergi açıkladı."),
    ("region", "Europe", "Avrupa'da stoklar düşük."),
    ("region", "Europe", "Avrupalı üreticiler uyardı."),
    ("region", "Saudi Arabia", "Suudi Arabistan'ın ihracatı arttı."),
    ("region", "Chile", "Şili'deki maden kapandı."),
    ("sector", "energy", "Enerji şirketleri yatırımı artırdı."),
    ("sector", "mining", "Madencilik sektörü daraldı."),
])
def test_a_turkish_post_names_what_the_model_said_in_english(kind, name, sentence):
    assert named(kind, name, sentence)


@pytest.mark.parametrize("kind, name, sentence", [
    ("commodity", "gold", "Bakır 9.000 doların altında kaldı."),            # altında = below
    ("commodity", "gold", "Raporda altını çizdiği riskler sıralandı."),
    ("commodity", "boron", "Borsada satışlar hızlandı."),
    ("commodity", "boron", "Boru hattında bakım başladı."),
    ("commodity", "urea", "Üretim yüzde 3 arttı."),
    ("commodity", "natural gas", "Sera gazı salımı arttı."),
    ("commodity", "copper", "Nikel fiyatı geriledi."),
    ("commodity", "zinc", "Çin'de talep zayıf."),
    ("commodity", "tin", "Bakır stokları azaldı."),
    ("commodity", "LNG", "Doğal gaz fiyatı yükseldi."),
    ("region", "China", "Çinko fiyatı yükseldi."),
    ("region", "China", "Fabrikada çini üretimi arttı."),
    ("region", "Russia", "Ruslan adlı gemi limana yanaştı."),
    ("region", "Iran", "Birandan bahsetti."),
    ("region", "United States", "Latin Amerika'da üretim arttı."),
    ("commodity", "corn", "Mısır'da doğal gaz talebi arttı."),
])
def test_a_part_of_another_word_names_nothing(kind, name, sentence):
    assert not named(kind, name, sentence)


def test_synonyms_give_one_key_and_my_tags_win(db):
    tag(db, "Petrol", "commodity", maps_to="oil")
    resolver = Resolver(db, SecList(lambda: []))

    def key(name, text, kind="commodity"):
        out, reason = resolver.resolve({"type": kind, "name": name, "role": "subject"}, None, text, [])
        return out["key"], reason

    assert key("crude oil", "Petrol arzı azaldı.") == ("commodity:oil", None)         # what my tag says
    assert key("aluminum", "Alüminyum arzı azaldı.") == ("commodity:aluminium", None)
    assert key("USA", "ABD açıkladı.", "region") == ("region:united-states", None)


def seen(quote, change, subject="copper", **more):
    return {"kind": "observation", "metric": "price", "change": change, "effect": "none", "quote": quote,
            "subjects": [{"type": "commodity", "name": subject}], "attribution": "fact", "state": "happened", **more}


@pytest.mark.parametrize("claimed, problem", [
    (seen("Orta Doğu'daki gerilim petrolü 90 dolara taşıdı.", "up", "oil"), None),
    (seen("Bakır yükselirken alüminyum geriledi.", "up"), None),
    (seen("Bakır yükselirken alüminyum geriledi.", "down"), "change_word_mismatch"),
    (seen("Bakır yükselirken alüminyum geriledi.", "down", "aluminium"), None),
    (seen("Bakır yükselirken alüminyum geriledi.", "up", "aluminium"), "change_word_mismatch"),
    (seen("Bakır yükselirken alüminyum yatay kaldı.", "down", "aluminium"), "change_word_mismatch"),
    (seen("Bakır, çinko ve nikel geriledi.", "down"), None),
    (seen("Bakır, çinko ve nikel geriledi.", "up"), "change_word_mismatch"),
    (seen("Bakır yükseldi, çinko ise düştü.", "down", "zinc"), None),
    (seen("Bakır fiyatı yükselmedi.", "up"), "change_negated"),
    (seen("Bakır fiyatı düşmedi.", "down"), "change_negated"),
    (seen("Bakır yükselmedi, geriledi.", "down"), None),
    (seen("Bakırda bir artış değil, sınırlı bir hareket var.", "up"), "change_negated"),
    (seen("Bakır fiyatındaki gerileme sürdü.", "down"), None),                        # a noun, not a negation
    (seen("Artık bakır düşük seviyede.", "down"), None),                              # no movement word at all
    (seen("Bakır stoklarındaki azalma sürüyor.", "down"), None),
    (seen("Bakır fiyatı yüzde 3 azalmış durumda.", "down"), None),                    # "-miş" is the past, not a no
    (seen("Çin'de talep artarken bakır geriledi.", "up", subjects=[{"type": "region", "name": "China"},
                                                                   {"type": "commodity", "name": "copper"}]),
     "change_word_mismatch"),
])
def test_the_movement_is_read_in_the_part_about_the_subject(claimed, problem):
    assert wording.movement_problem(claimed) == problem


def driver(quote, effect="supply_down", metric="supply_volume", change="down", **more):
    return {"kind": "driver", "attribution": "fact", "state": "happened", "effect": effect, "metric": metric, "change": change,
            "quote": quote, "subjects": [{"type": "commodity", "name": "copper"}], **more}


@pytest.mark.parametrize("claimed, expected", [
    (driver("Grev nedeniyle bakır üretimi durdu."), []),
    (driver("Grev nedeniyle bakır arzı kesildi, fiyat yükseldi."), []),                  # the price moving is not the supply
    (driver("Grev sürse de bakır üretimi durmadı."), ["change_negated"]),
    (driver("Sel bakır madenindeki üretimi etkilemedi, kesinti yaşanmadı."), ["change_negated"]),
    (driver("Bakır üretimi bu çeyrekte azalmadı."), ["change_negated"]),
    (driver("Bakır üretimi yüzde 4 arttı.", change="down"), ["change_word_mismatch"]),
    (driver("Bakır üretimi yüzde 4 arttı.", effect="supply_down", change="up"), ["effect_change_mismatch", ]),
    (driver("Gerilim bakır arzını tehdit ediyor."), ["forecast_wording"]),
    (driver("Grevin bakır arzını azaltabileceği belirtildi."), ["forecast_wording"]),
    (driver("Bakır arzının gelecek ay azalacağı açıklandı."), ["forecast_wording"]),
    (driver("Bakır üretimi durdu; şirket gelecek yıl yatırım yapacağını açıkladı."), []),   # the future is about something else
    (driver("Madende bakır üretiminin durduğu iddia edildi."), ["allegation_wording"]),
    (driver("Bakır talebine 500 MW kapasiteli santral eklendi.", "demand_up", "demand_volume", "up"), ["capacity_wording"]),
    (driver("Bakır talebi 900 megavatsaat arttı.", "demand_up", "demand_volume", "up"), []),
    (driver("İddialı hedefe rağmen bakır üretimi düştü."), []),
    (driver("Bakır üretimi beklenenden fazla düştü."), []),
    (driver("Bakır ihracatı durmadı, sevkiyat arttı.", "supply_up", "supply_volume", "up"), []),
])
def test_wording_is_read_against_what_the_model_said(claimed, expected):
    assert wording.reasons(claimed) == expected


def coal(quote, effect="supply_up", metric="supply_volume", change="up"):
    return driver(quote, effect, metric, change, subjects=[{"type": "commodity", "name": "coking coal"}])


@pytest.mark.parametrize("claimed", [
    coal("Kurgu bölgesindeki dört koklaşabilir kömür madeni üretime yeniden başladı."),
    coal("Limanlardaki koklaşabilir kömür stokları yüzde 4 arttı.", "inventory_up", "inventory"),
    driver("Yenilenebilir enerji üretimi yüzde 9 arttı.", "supply_up", change="up"),
    driver("Üretimde yenilenebilir enerji payı ve yenilenebilir kaynak kullanımı arttı.", "supply_up", change="up"),
    driver("Ekilebilir arazi daraldı, üretim azaldı."),
    driver("Sürdürülebilir havacılık yakıtı üretimi yükseldi.", "supply_up", change="up"),
    driver("Kullanılabilir bakır stokları azaldı.", "inventory_down", "inventory"),
    driver("Yenilebilir yağ ithalatı düştü.", "demand_down", "demand_volume"),
    driver("Yenilenebilirlerin üretimi arttı.", "supply_up", change="up"),
    driver("Üretimde sürdürülebilirlik arttı.", "supply_up", change="up"),
])
def test_an_adjective_that_ends_like_may_is_not_a_forecast(claimed):
    assert "forecast_wording" not in wording.reasons(claimed)


@pytest.mark.parametrize("quote", [
    "Koklaşabilir kömür üretimi artabilir.",                         # the adjective hides no forecast beside it
    "Yenilenebilir enerji üretiminin artması bekleniyor.",
    "Yenilenebilir enerji üretimi gelecek yıl artacak.",
    "Üretim anlaşması yenilenebilir.",                               # "may be renewed", not "renewable"
    "Üretim anlaşması yenilenebilir, stoklar arttı.",                # the next clause is not the thing described
    "Üretim için bu stoklar kullanılabilir denildi.",
    "Üretim anlaşması yenilenebilirse arz artar.",
    "Bakır üretimi bu çeyrekte düşebilir.",
    "Grev bakır üretimini durdurabilir.",
    # the adjective is let through where it stands only, not everywhere the same word is written
    "Yenilenebilir enerji üretim anlaşması yenilenebilir.",
    "Kullanılabilir bakır stokları azaldı, kalan stoklar üretimde kullanılabilir.",
    # a word after "may" does not make it an adjective
    "Bakır stokları üretim için kullanılabilir ve ithalat azalır.",
    "Buğday ekilebilir ya da arazi boş bırakılır.",
    "Üretim anlaşması yenilenebilir veya iptal edilir.",
    "Bu kömür üretimde koklaşabilir ve ithalat azalır.",
    "Üretim sürdürülebilir çünkü stoklar yeterli.",
    "Üretim anlaşmaları yenilenebilirler.",
    "Üretim anlaşması yenilenebilir, enerji üretimi arttı.",         # its noun, but behind a comma
])
def test_may_stays_a_forecast(quote):
    assert "forecast_wording" in wording.reasons(driver(quote))


@pytest.mark.parametrize("quote, metric", [
    ("Yenilenebilir enerji üretim anlaşması yenilenebilir.", "supply_volume"),
    ("Bakır stokları üretim için kullanılabilir ve ithalat azalır.", "inventory"),
    ("Bakır stokları üretim için kullanılabilir ve ithalat azalır.", "supply_volume"),
    ("Buğday ekilebilir ya da arazi boş bırakılır.", "supply_volume"),
    ("Buğday ekilebilir ya da arazi boş bırakılır.", None),
])
def test_the_reviewed_sentences_stay_forecasts_whatever_the_metric(quote, metric):
    assert "forecast_wording" in wording.reasons(driver(quote, metric=metric))


def stored_claim(number=1, reasons=(), **changes):
    base = {"id": number, "verdict": "flagged" if reasons else "accepted", "reasons": list(reasons), "kind": "driver",
            "attribution": "fact", "state": "happened", "effect": "supply_down", "metric": "supply_volume", "change": "down",
            "source_name": "Kurgu", "source_class": "primary",
            "subjects": [{"type": "commodity", "key": "commodity:copper", "role": "subject"}]}
    return {**base, **changes}


@pytest.mark.parametrize("changes, kind", [
    ({}, "confirmed"), ({"state": "planned"}, "planned"), ({"attribution": "forecast", "state": "forecast"}, "forecast"),
    ({"attribution": "allegation"}, "allegation"), ({"state": None}, "unconfirmed"),
    ({"reasons": ("forecast_wording",)}, "forecast"), ({"reasons": ("allegation_wording",)}, "allegation"),
    ({"reasons": ("capacity_wording",)}, "capacity"),
])
def test_only_confirmed_signals_are_counted_and_the_others_are_kept(changes, kind):
    found = impacts.impacts([stored_claim(**changes)])
    price = next(r for r in found if r["basis"] == "rule")
    assert price["status"] == kind and price["direction"] == "positive"               # kept, whatever it is
    shown = {"confirmed": "supply_pressure", "forecast": "forecast"}.get(kind)
    assert impacts.price_signals(found) == ({"commodity:copper": {shown: "positive"}} if shown else {})
    assert any(r["basis"] == "hypothesis" for r in found) == (kind == "confirmed")


def test_a_forecast_does_not_cancel_a_fact_and_a_contradicted_claim_gives_nothing():
    found = impacts.impacts([stored_claim(), stored_claim(2, effect="supply_up", change="up", attribution="forecast",
                                                          state="forecast")])
    assert impacts.price_signals(found) == {"commodity:copper": {"supply_pressure": "positive", "forecast": "negative"}}
    assert impacts.impacts([stored_claim(reasons=("change_negated",))]) == []


# --- where a name is supported ------------------------------------------------------------------------------------------

STRIKE_QUOTE = "Grev nedeniyle madende üretim tamamen durdu."
UNRELATED = "Nikel stokları Londra'da bu hafta yeniden arttı."


def resolved(db, text, quote=STRIKE_QUOTE, name="copper", title=None, tags=(), kind="commodity", companies=(), **more):
    claimed = {"kind": "driver", "metric": "supply_volume", "quote": quote, "quote_start": checks.locate(quote, text), **more}
    out, reason = Resolver(db, SecList(lambda: [])).resolve({"type": kind, "name": name, "role": "direct"}, title, text,
                                                            list(tags), claimed, list(companies))
    return out and out["evidence"], reason


@pytest.mark.parametrize("text, extra, expected", [
    # named in the passage
    (f"Bakır madeninde {STRIKE_QUOTE}", {"quote": f"Bakır madeninde {STRIKE_QUOTE}"}, "quote"),
    # implicit: the sentence before, in the same paragraph, is about it alone
    (f"Şili'de bakır piyasasının gözü Kurgu sahasında. {STRIKE_QUOTE}", {}, "context"),
    (f"Bakırda gözler sahada. İşçiler pazartesi toplandı. {STRIKE_QUOTE}", {}, "context"),
    # implicit: a post about one thing
    (f"İşçiler pazartesi toplandı.\n{STRIKE_QUOTE}", {"title": "Bakırda arz endişesi"}, "topic"),
    (f"İşçiler pazartesi toplandı.\n{STRIKE_QUOTE}", {"tags": ["Bakır"]}, "topic"),
])
def test_a_name_in_or_clearly_around_the_passage_is_supported(db, text, extra, expected):
    assert resolved(db, text, **extra) == (expected, None)


@pytest.mark.parametrize("text, extra", [
    # the nearest sentence that names anything is about another metal
    (f"Bakır fiyatı haftaya yükselişle başladı. {UNRELATED} {STRIKE_QUOTE}", {}),
    # the sentence before names two: which one is not for code to say
    (f"Bakır yükseldi, nikel ise geriledi. {STRIKE_QUOTE}", {}),
    # named only in another paragraph of a post about several things, whatever the title says
    (f"{UNRELATED}\n{STRIKE_QUOTE}\nBakır ayrı bir konu olarak izleniyor.", {"title": "Bakır ve nikel"}),
    # too far back
    (f"Bakır izleniyor. Bir. İki cümle daha var. Üçüncü cümle burada. {STRIKE_QUOTE}\n{UNRELATED}", {}),
    # a tag alone does not make a claim about it when the post has another metal
    (f"{UNRELATED}\n{STRIKE_QUOTE}", {"tags": ["Bakır"]}),
    # a bulletin's items are unrelated: its title says nothing about one of them
    (f"Merkez bankası toplandı.\n{STRIKE_QUOTE}", {"title": "Bakır ve gündem", "article_kind": "bulletin"}),
])
def test_a_name_elsewhere_in_the_post_supports_nothing(db, text, extra):
    assert resolved(db, text, **extra) == (None, "entity_not_local")


def test_the_passage_about_another_metal_is_not_the_claimed_one(db):
    quote = "Nikel madeninde grev nedeniyle üretim durdu."
    assert resolved(db, f"Bakır yükseldi. {quote}", quote) == (None, "entity_not_local")
    mixed = "Bakır yükselirken nikel madeninde üretim durdu."
    assert resolved(db, mixed, mixed) == (None, "entity_not_local")                      # the production is the nickel's
    assert resolved(db, mixed, mixed, "nickel") == ("quote", None)
    strike = "Bakır yükselirken nikel madeninde grev var."                           # no metric word, still the nickel's
    assert resolved(db, strike, strike) == (None, "entity_not_local")
    because = "Bakır fiyatları yükseldi, çünkü Şili'deki sahada grev var."
    assert resolved(db, because, because) == ("quote", None)
    both = "Bakır ve nikel üretimi aynı ayda düştü."
    assert resolved(db, both, both) == ("quote", None)


def test_lng_beside_natural_gas_is_one_thing_and_a_company_needs_the_passage_too(db):
    text = f"LNG terminalinde doğal gaz akışı izleniyor. {STRIKE_QUOTE}"
    assert resolved(db, text, name="natural gas") == ("context", None)
    near = f"Kurgu Madencilik sahayı işletiyor. {STRIKE_QUOTE}"
    assert resolved(db, near, name="Kurgu Madencilik", kind="company") == ("context", None)
    far = f"Kurgu Madencilik temettü açıkladı. Uydurma Metals ise sahayı işletiyor. {STRIKE_QUOTE}"
    assert resolved(db, far, name="Kurgu Madencilik", kind="company", companies=["Uydurma Metals"]) == (None, "entity_not_local")


BOARD = ("Bakır fiyatı haftaya yükselişle başladı.\n"
         "Nikel tarafında Uydurma sahasında grev nedeniyle üretim tamamen durdu.\n"
         "Kurgu sahasında ise bakır üretimi grev yüzünden kesildi.")


def test_a_post_about_several_metals_counts_only_what_its_passages_support(db, monkeypatch, on, copper):
    tag(db, "Nikel", "commodity", maps_to="nickel")
    post(db, 1, BOARD)
    nickel_line, copper_line = BOARD.split("\n")[1:]
    wrong = claim(nickel_line, anchor="Uydurma")                              # the model says copper for the nickel strike
    right = claim(copper_line, ref="c2", anchor="Kurgu")
    fake(monkeypatch, Model({"Nikel tarafında": answer(wrong, right, kind="bulletin")}))
    run(db)
    first, second = report.claims(db)
    assert (first["verdict"], first["reasons"]) == ("flagged", ["mention_not_local"])
    assert first["subjects"][0]["key"] == "commodity:copper" and first["subjects"][0]["evidence"] is None    # kept
    assert second["verdict"] == "accepted" and second["subjects"][0]["evidence"] == "quote"
    found = impacts.impacts([first])
    assert {r["status"] for r in found} == {"unsupported"} and impacts.price_signals(found) == {}
    assert impacts.price_signals(impacts.impacts([first, second])) == {"commodity:copper": {"supply_pressure": "positive"}}
    assert "(not supported here)" in "\n".join(report.article(db, 1))


def test_an_unsupported_name_brings_no_claims_together(db, monkeypatch, on, copper):
    post(db, 1, BOARD)
    nickel_line, copper_line = BOARD.split("\n")[1:]
    fake(monkeypatch, Model({"Nikel tarafında": answer(claim(nickel_line, anchor=None), claim(copper_line, ref="c2", anchor=None))}))
    stats = run(db).links
    assert (stats.new, stats.joined, stats.asked) == (2, 0, 0)


def test_claims_stored_before_the_check_are_not_counted_when_flagged_for_their_name():
    old = stored_claim(reasons=("entity_not_named",))
    assert impacts.price_signals(impacts.impacts([old])) == {}
    assert impacts.price_signals(impacts.impacts([stored_claim()])) == {"commodity:copper": {"supply_pressure": "positive"}}


# --- events -----------------------------------------------------------------------------------------------------------------

MINE = "Kurgu sahasında bakır üretimi grev nedeniyle durdu."
SAME = "Grev yüzünden sahadaki bakır arzı kesildi."
OTHER_MINE = "Uydurma sahasında bakır üretimi sel nedeniyle durdu."
SAID = "Şirket bakır tarafını yakından izlediğini söyledi."


@pytest.fixture
def copper(db):
    tag(db, "Bakır", "commodity", maps_to="copper")


def event_count(db):
    return len(events.memberships(db))


def test_claims_of_one_development_are_one_event_without_a_question(db, monkeypatch, on, copper):
    post(db, 1, f"{MINE} {SAME}")
    model = Model({MINE: answer(claim(MINE, anchor=None, development="d1"),
                                claim(SAME, ref="c2", anchor=None, development="d1"))})
    fake(monkeypatch, model)
    stats = run(db).links
    assert (stats.new, stats.joined, stats.asked, event_count(db)) == (1, 1, 0, 1) and model.links == []


@pytest.mark.parametrize("second", [
    {"anchor": "Uydurma", "cause": "weather"},          # two places
    {"anchor": None, "cause": "weather"},               # two causes
    {"anchor": None, "effect": "supply_up", "change": "up", "cause": None},          # the other way round
    {"anchor": None, "country": "Peru"},
])
def test_two_developments_of_one_post_stay_two_events(db, monkeypatch, on, copper, second):
    post(db, 1, f"{MINE} {OTHER_MINE}")
    model = Model({MINE: answer(claim(MINE, anchor="Kurgu", development="d1"),
                                claim(OTHER_MINE, ref="c2", development="d2", **second))}, link="development")
    fake(monkeypatch, model)
    stats = run(db).links
    assert stats.new == 2 and event_count(db) == 2
    assert stats.joined == 0 and model.links == []       # the model already called them two: nothing more to ask


def test_the_items_of_a_bulletin_are_not_grouped(db, monkeypatch, on, copper):
    post(db, 1, f"{MINE} {SAME}")
    fake(monkeypatch, Model({MINE: answer(claim(MINE, anchor=None), claim(SAME, ref="c2", anchor=None), kind="bulletin")}))
    stats = run(db).links
    assert (stats.new, stats.joined) == (2, 0)


def test_an_anchor_written_two_ways_is_one_anchor():
    assert events.anchor_key("Escondida mine") == events.anchor_key("Escondida") == "escondida"
    assert events.anchor_key("Hürmüz Boğazı") == events.anchor_key("Strait of Hormuz")
    assert events.anchor_key("Grasberg") != events.anchor_key("Escondida")
    assert events.anchor_key("The Project") == "the-project"           # nothing telling: kept whole


def test_a_bare_statement_opens_no_event_and_is_put_under_the_one_of_its_post(db, monkeypatch, on, copper):
    post(db, 1, f"{MINE} {SAID}", day=23)
    post(db, 2, SAID + " Başka yazı.", day=25)
    said = claim(SAID, ref="c2", kind="statement", effect="none", cause=None, metric=None, change=None, anchor=None)
    model = fake(monkeypatch, Model({MINE: answer(claim(MINE), said), "Başka yazı": answer(said)}))
    stats = run(db).links
    assert (stats.new, stats.supported, stats.asked, event_count(db)) == (1, 1, 0, 1)
    assert [len(ids) for ids in events.memberships(db).values()] == [2]
    assert len(report.claims(db)) == 3 and events.waiting(db) == []                   # the third stays as evidence only
    assert len(model.calls) == 1 and run(db).links.supported == 0


# --- failures ---------------------------------------------------------------------------------------------------------------

class Broken(Subscription):
    """A subscription whose calls fail `times` times."""

    def __init__(self, times, **failure):
        super().__init__(Model())
        self.times, self.failure, self.sizes = times, failure, []

    def ask(self, system, payload, max_tokens, **kwargs):
        self.sizes.append(payload.count('"article":'))
        if self.times:
            self.times -= 1
            raise executors.Failed("broken", **self.failure)
        return super().ask(system, payload, max_tokens, **kwargs)


def two_posts(db):
    post(db, 1, MINE, day=23)
    post(db, 2, SAME, day=24)


def statuses(db):
    return rows(db, "SELECT article_id, status, reason FROM radar_enrichments WHERE status != 'started' ORDER BY id")


def test_an_infrastructure_failure_uses_no_try_and_keeps_the_batch(db, on):
    two_posts(db)
    executor = Broken(1)
    first = run(db, executor=executor)
    assert (first.failed, first.deferred, first.waiting) == (0, 2, 2) and "no try used" in first.note
    assert statuses(db) == [(1, "interrupted", "infrastructure"), (2, "interrupted", "infrastructure")]
    assert run(db, executor=executor).ok == 2 and executor.sizes == [2, 2]            # at once, and together


def test_articles_that_keep_breaking_the_run_are_asked_alone_and_then_wait(db, on):
    two_posts(db)
    executor = Broken(99)
    for _ in range(3):
        run(db, executor=executor)
    assert executor.sizes == [2, 2, 1]                                                  # alone after two
    for _ in range(6):
        run(db, executor=executor)
    calls = len(executor.sizes)
    assert run(db, executor=executor).waiting == 0 and len(executor.sizes) == calls      # three each: they wait
    executor.times = 0
    assert run(db, NOW + timedelta(hours=21), executor=executor).ok == 2                # no try was used up


def test_an_article_that_keeps_breaking_runs_is_asked_after_the_fresh_ones(db, on):
    post(db, 1, MINE, day=23)
    executor = Broken(2)
    run(db, executor=executor)
    run(db, executor=executor)
    post(db, 2, SAME, day=24)
    post(db, 3, OTHER_MINE, day=25)
    assert run(db, executor=executor).ok == 3 and executor.sizes == [1, 1, 2, 1]


def test_a_poisonous_article_does_not_hold_the_others_up(db, on):
    two_posts(db)
    post(db, 3, OTHER_MINE, day=25)
    radar_executor = Broken(0)

    def ask(system, payload, max_tokens, **kwargs):
        if MINE in payload:
            raise executors.Failed("timeout")
        return Subscription.ask(radar_executor, system, payload, max_tokens, **kwargs)

    radar_executor.ask = ask
    for _ in range(4):
        run(db, executor=radar_executor)
    assert [r[0] for r in rows(db, "SELECT article_id FROM radar_enrichments WHERE status = 'ok' ORDER BY article_id")] == [2, 3]


@pytest.mark.parametrize("failure, reason", [({"cut": True}, "all_models_cut"), ({"content": True}, "model_acted")])
def test_a_failure_an_input_caused_is_charged_only_once_the_article_is_alone(db, on, failure, reason):
    two_posts(db)
    executor = Broken(3, **failure)
    assert run(db, executor=executor).deferred == 2
    assert statuses(db) == [(1, "interrupted", "batch_" + reason), (2, "interrupted", "batch_" + reason)]
    assert run(db, executor=executor).failed == 2 and executor.sizes == [2, 1, 1]
    assert statuses(db)[-2:] == [(1, "failed", reason), (2, "failed", reason)]


def test_a_batch_answer_that_cannot_be_read_splits_the_batch(db, monkeypatch, on):
    two_posts(db)
    model = fake(monkeypatch, Model({MINE: "not json"}))
    first = run(db)
    assert (first.failed, first.deferred) == (0, 2)
    second = run(db)
    assert (second.ok, second.failed) == (1, 1) and len(model.calls) == 3


# --- replay -----------------------------------------------------------------------------------------------------------------

def test_replay_shows_what_todays_rules_change_and_writes_nothing(db, monkeypatch, on, copper, capsys):
    post(db, 1, MINE, day=23)
    post(db, 2, SAME, day=24)
    fake(monkeypatch, Model({MINE: answer(claim(MINE)), SAME: answer(claim(SAME))}, link="development"))
    run(db)
    db.execute("DROP TRIGGER radar_claims_no_update")             # only to fake verdicts an older code would have stored
    db.execute("UPDATE radar_claims SET verdict = 'flagged', reasons = '[\"entity_not_named\"]' WHERE article_id = 1")
    db.commit()
    before = "\n".join(db.iterdump())

    def no_network(*args, **kwargs):
        raise AssertionError("replay must not reach a model or SEC")

    monkeypatch.setattr(executors, "chosen", no_network)
    monkeypatch.setattr("shared.sec._get", no_network)
    assert cli.main(["enrich-replay"]) == 0
    text = capsys.readouterr().out
    assert "Replay of 2 stored answer(s), 2 claim(s)" in text
    assert "stored 1 / 1 / 0 → now 2 / 0 / 0" in text and "entity_not_named: 1 → 0" in text
    assert "Events over these claims: stored 1 → now 1." in text and "joined from a recorded link 1" in text
    assert "article 1 · claim 1: flagged (entity_not_named) → accepted (-)" in text
    assert "commodity:copper · price · supply · positive: 1 (2) → 1 (2)" in text and "total:" in text
    assert "\n".join(db.iterdump()) == before and MINE not in text


def test_replay_reports_how_the_confirmed_counts_change(db, monkeypatch, on, copper, capsys):
    post(db, 1, BOARD)
    nickel_line, copper_line = BOARD.split("\n")[1:]
    said = claim(copper_line, ref="c2", anchor="Kurgu", attribution="forecast", state="forecast")
    fake(monkeypatch, Model({"Nikel tarafında": answer(claim(nickel_line, anchor="Uydurma"), said, kind="bulletin")}))
    run(db)
    before = "\n".join(db.iterdump())
    assert cli.main(["enrich-replay"]) == 0
    text = capsys.readouterr().out
    # the first rules counted both as copper pressure; now one is not supported and the other is a forecast
    assert "commodity:copper · price · supply · positive: 2 (2) → 0 (0)" in text
    assert "commodity:copper · supply_volume · reported · negative: 2 (2) → 0 (0)" in text and "total: 4 (4) → 0 (0)" in text
    assert "\n".join(db.iterdump()) == before


def test_replay_skips_a_post_whose_text_changed(db, monkeypatch, on, copper):
    post(db, 1, MINE)
    fake(monkeypatch, Model({MINE: answer(claim(MINE))}))
    run(db)
    db.execute("UPDATE articles SET full_text = ? WHERE id = 1", (SAME,))
    db.commit()
    lines = replay.run(db, view.cfg()["enrich"])
    assert "Replay of 0 stored answer(s)" in lines[0]
    assert lines[-1] == "Skipped article 1: its text or the input limit changed since it was asked."
