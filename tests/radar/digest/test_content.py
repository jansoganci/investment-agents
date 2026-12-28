"""What the digest says, on the three made-up days and on a few edge days."""

import sqlite3

import pytest

from shared import clock
from shared.radar import digest, impacts
from shared.radar.digest import developments, source
from shared.radar.digest.options import Options
from shared.radar.digest.render import length, render
from tests.radar.digest import scenarios
from tests.radar.digest.scenarios import DAY, NOW, at, job, post, scan
from tests.radar.helpers import SECRET_BODY


def built(db, previous_failed=False, **options):
    db.commit()
    chosen = Options(**options)
    conn = source.connect()
    try:
        return digest.build(conn, DAY, NOW, chosen, previous_failed)
    finally:
        conn.close()


@pytest.fixture
def clocks(monkeypatch):
    return scenarios.Clock(monkeypatch)


def topic(found, group, label):
    return next(t for t in found.topics.groups[group] if t.label == label)


def test_normal_day(db, monkeypatch):
    scenarios.normal(db, monkeypatch)
    found = built(db)
    c = found.collection
    assert (c.verdict, c.expected, c.confirmed, c.new, c.cut, c.analysed, c.analysable) == ("ok", 3, 3, 9, 1, 8, 8)
    copper = topic(found, "commodity", "Bakır")
    assert (copper.articles, copper.events, copper.change) == (4, 2, "up")     # two strike posts are one event
    assert (topic(found, "commodity", "Nikel").articles, topic(found, "commodity", "Nikel").events_partial) == (2, True)
    first = found.findings.developments[0]
    assert first.title == "Kurgu Madencilik bakır üretimini durdurdu" and first.articles == 2
    assert first.sources[0].url.endswith("/ornek-1/")                          # the post of the leading claim comes first
    assert all(d.confidence in ("düşük", "orta") for d in found.findings.developments)
    assert [m[:2] for m in found.findings.moves] == [("Bakır", "↓")]
    assert found.findings.closes[0][:2] == ("Brent", 71.9)


def test_a_price_that_only_moved_is_no_development_and_a_forecast_is_no_pressure(db, monkeypatch):
    scenarios.normal(db, monkeypatch)
    found = built(db).findings
    assert not any("geri çekilme" in d.title for d in found.developments)
    assert "Petrol" not in [name for name, _ in found.pressure]                # only a forecast spoke about oil
    assert "Nikel" not in [name for name, _ in found.pressure]                 # planned, not happened
    assert [who for who, _, _ in found.forecasts] == ["Örnek Bank"]


def test_geopolitical_day_shows_the_other_side_once(db, monkeypatch):
    scenarios.geopolitical(db, monkeypatch)
    found = built(db, top=5)                   # beyond the default three, so that the folding shows
    listed = found.findings.developments
    halt = listed[0]
    assert halt.title.startswith("Kurgu Boğazı") and halt.articles == 3
    assert halt.counter.url.endswith("/ornek-5/") and "ters yönde haber" in halt.against[0]
    assert "Kuzey kanalından yükleme yeniden başladı" not in [d.title for d in listed]
    assert "Ham petrole yeni yaptırım önerisi" in [d.title for d in listed]
    assert len(listed) == 5 and found.findings.hidden == 1
    assert dict(found.findings.pressure)["Petrol"]["supply"][0] == "↑↓"        # never netted into one direction
    assert "Petrol" not in [name for name, _ in found.findings.hypotheses]     # and no hypothesis from a contradiction


def test_repetition_cannot_outrank_substance():
    weak = {"effect": "none", "cause": "other", "state": None, "metric": None, "attribution": "fact", "source_class": "none",
            "value_text": None, "verdict": "accepted", "subjects": [], "reasons": []}
    strong = {**weak, "effect": "supply_down", "cause": "disruption", "state": "happened", "source_class": "primary",
              "subjects": [{"type": "commodity", "key": "commodity:copper", "evidence": "quote"}]}
    assert developments._score([weak], 50, False) < developments.MIN_SCORE < developments._score([strong], 1, False)
    assert developments._score([weak], 50, False) - developments._score([weak], 1, False) == 2


def test_failed_day(db, monkeypatch):
    scenarios.failed(db, monkeypatch)
    found = built(db, previous_failed=True)
    c = found.collection
    assert c.verdict == "partial" and not c.complete_picture
    assert (c.expected, c.slots["partial"], c.slots["failed"], c.slots["missing"]) == (3, 1, 1, 1)
    assert c.failed_runs == {"eye": 1, "radar-sync": 1} and c.sync_stale and c.ai_paused_until
    assert c.processing[("summary", "failed")] == 1
    assert not found.findings.developments
    assert [title for title, _ in found.findings.headlines] == ["Alüminyuma ek gümrük vergisi gündemde",
                                                                "Bakır madeninde grev kararı"]
    text = render(found, Options())
    assert "Dünkü özet teslim edilemedi" in text and "Analiz olmadığı için" in text and "olay ?" in text


def test_passes_without_a_slot_are_unknown_not_missing_and_not_confirmed(db, clocks, monkeypatch):
    scenarios.switches(monkeypatch, enrich_on=False, sync_on=False)
    clocks.set(at(26, 13))
    scan(db, job(db, "eye", at(26, 13)), None, day=26)
    clocks.set(at(27, 13))
    scan(db, job(db, "eye", at(27, 13)), None)
    clocks.set(None)
    post(db, 1, "Not.", title="Bir not")
    c = built(db).collection
    assert (c.verdict, c.slots["unknown"], c.slots["missing"], c.confirmed, c.unlabelled) == ("unverified", 3, 0, 0, 1)
    assert "Saat etiketi olmayan" in render(built(db), Options())


def test_nothing_ever_recorded_is_unknown_and_not_no_news(db):
    found = built(db)
    assert found.collection.verdict == "unknown" and found.collection.slots["unknown"] == 3
    text = render(found, Options())
    assert "bilinmiyor" in text and "“haber yok” demek değil" in text


def test_a_tracked_day_without_a_pass_is_down(db, clocks):
    clocks.set(at(25, 13))
    scan(db, job(db, "eye", at(25, 13)), "13:00", day=25)
    clocks.set(None)
    c = built(db).collection
    assert c.verdict == "down" and c.slots["missing"] == 3


def test_without_enrichment_the_digest_still_says_what_it_can(db, monkeypatch, clocks):
    scenarios.switches(monkeypatch, enrich_on=False, sync_on=False)
    scenarios.tags(db)
    clocks.set(at(27, 13))
    scan(db, job(db, "eye", at(27, 13)), "13:00")
    clocks.set(None)
    post(db, 1, "Grev.", title="Bakır madeninde grev", tags=["Bakır"])
    text = render(built(db), Options())
    assert "Analiz: kapalı" in text and "ANALİZ EDİLMEMİŞ BAŞLIKLAR" in text and "Senkron kapalı" in text
    assert "karşılaştırma için yeterli veri yok" in text and "▲" not in text


def test_no_article_falls_between_two_digests(db):
    post(db, 1, "a", day=26, hour=20, title="before the cut")
    post(db, 2, "b", day=26, hour=22, title="after the cut")
    post(db, 3, "c", day=27, hour=22, title="tomorrow")
    db.commit()
    conn = source.connect()
    try:
        today = source.window(DAY, "21:00", NOW)
        assert [a.title for a in source.articles(conn, today.start, today.end)] == ["after the cut"]
        assert [a.title for a in source.articles(conn, today.back(1).start, today.back(1).end)] == ["before the cut"]
    finally:
        conn.close()


def test_the_window_follows_the_configured_time():
    early = source.window(DAY, "18:30", NOW)
    assert clock.local(early.start).strftime("%d %H:%M") == "26 18:30" and clock.local(early.end).strftime("%d %H:%M") == "27 18:30"


@pytest.mark.parametrize("sql", ["SELECT full_text FROM articles", "SELECT * FROM stocks", "SELECT error FROM runs",
                                 "SELECT close FROM prices", "DELETE FROM articles", "UPDATE runs SET status = 'ok'"])
def test_the_reading_connection_refuses_everything_else(db, sql):
    conn = source.connect()
    try:
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(sql).fetchall()
    finally:
        conn.close()


def test_no_article_text_reaches_the_message_and_it_fits(db, monkeypatch):
    scenarios.normal(db, monkeypatch)
    db.execute("UPDATE articles SET full_text = ?", (SECRET_BODY,))
    text = render(built(db), Options())
    assert SECRET_BODY not in text and length(text) <= 4096


def test_building_writes_nothing(db, monkeypatch):
    scenarios.normal(db, monkeypatch)
    db.commit()
    before = db.execute("PRAGMA data_version").fetchone()[0]
    render(built(db), Options())
    assert db.execute("PRAGMA data_version").fetchone()[0] == before


def test_one_commodity_takes_at_most_two_places_and_top_is_honoured(db, monkeypatch):
    scenarios.geopolitical(db, monkeypatch)
    found = built(db, top=8)                                  # the third oil event stays out, and is counted
    assert [d.commodity for d in found.findings.developments].count("crude oil") == developments.PER_COMMODITY
    assert len(found.findings.developments) == 5 and found.findings.hidden == 1
    assert len(built(db, top=3).findings.developments) == 3
    monkeypatch.setattr(developments, "PER_COMMODITY", 8)     # without that cap, a top above five is not cut back to five
    more = built(db, top=8)
    text = render(more, Options(top=8, max_length=20_000))
    assert len(more.findings.developments) == 6
    assert "İNCELENMEYE DEĞER 6 GELİŞME" in text and "gelişme daha" not in text


def test_a_concluded_claim_is_never_a_price_move_a_pressure_or_a_development(db, monkeypatch):
    scenarios.switches(monkeypatch)
    scenarios.tags(db)
    driver, move = "Uydurma bir sonuç cümlesi.", "Uydurma bir fiyat cümlesi."
    post(db, 1, driver, title="Bakır notu", tags=["Bakır"])
    post(db, 2, move, title="Nikel notu", tags=["Nikel"])
    scenarios.analyse(db, {
        driver: scenarios.said(driver, "copper", reading="inferred", source_class="primary", value_text="yüzde 5"),
        move: scenarios.said(move, "nickel", kind="observation", effect="none", cause=None, metric="price", reading="inferred"),
    }, at(27, 20, 30))
    found = built(db).findings
    assert found.moves == [] and found.pressure == [] and found.hypotheses == []
    assert found.developments == []


MOVEMENTS = "Yazıda bildirilen fiyat hareketi"


def one_move(db, monkeypatch, quote="Bakır fiyatı yüzde 2 yükseldi.", **changes):
    """The digest of one post whose only claim is an observed rise of the copper price."""
    scenarios.switches(monkeypatch)
    scenarios.tags(db)
    post(db, 1, quote, title="Bakır notu", tags=["Bakır"])
    seen = {"kind": "observation", "effect": "none", "cause": None, "metric": "price", "change": "up", "reading": "stated"}
    scenarios.analyse(db, {quote: scenarios.said(quote, "copper", **{**seen, **changes})}, at(27, 20, 30))
    return built(db)


def test_a_confirmed_observation_is_an_actual_price_movement(db, monkeypatch):
    found = one_move(db, monkeypatch)
    assert [name for name, *_ in found.findings.moves] == ["Bakır"]
    assert MOVEMENTS in render(found, Options())


@pytest.mark.parametrize("changes, section", [
    ({"reasons": ["forecast_wording"]}, "forecasts"),
    ({"state": "forecast"}, "forecasts"),
    ({"attribution": "forecast"}, "forecasts"),
    ({"reasons": ["allegation_wording"]}, "allegations"),
    ({"attribution": "allegation"}, "allegations"),
    ({"state": "planned"}, None),
    ({"state": "proposed"}, None),
    ({"reasons": ["capacity_wording"]}, None),
    ({"reading": "inferred"}, None),
    ({"reading": "inferred", "attribution": "forecast", "state": "forecast"}, None),
    ({"state": None}, None),
])
def test_only_a_confirmed_observation_is_an_actual_price_movement(db, monkeypatch, changes, section):
    found = one_move(db, monkeypatch, **changes)
    assert found.findings.moves == [] and MOVEMENTS not in render(found, Options())
    assert bool(found.findings.forecasts) == (section == "forecasts")            # each stays under its own label
    assert bool(found.findings.allegations) == (section == "allegations")


# Stored with no reason, as claims were before the wording check reached observations (shared/radar/wording.py)
@pytest.mark.parametrize("quote, section", [
    ("Bakır fiyatı gelecek hafta yükselecek.", "forecasts"),
    ("Bakır fiyatının yükselmesi bekleniyor.", "forecasts"),
    ("Bakır fiyatı yüzde 5 daha yükselebilir.", "forecasts"),
    ("Bakır fiyatında yükseliş tahmin ediliyor.", "forecasts"),
    ("Bakır fiyatının yüzde 5 yükseldiği iddia ediliyor.", "allegations"),
])
def test_a_forecast_or_a_rumour_worded_observation_is_not_an_actual_movement(db, monkeypatch, quote, section):
    found = one_move(db, monkeypatch, quote)
    assert found.findings.moves == [] and MOVEMENTS not in render(found, Options())
    assert len(getattr(found.findings, section)) == 1


@pytest.mark.parametrize("quote", [
    "Faiz indirimi beklentisiyle bakır fiyatı yüzde 1 yükseldi.",
    "Arz endişesiyle bakır fiyatı yüzde 2 yükseldi.",
    "Açıklanacak veri öncesinde bakır fiyatı yükseldi.",
    "Bakır fiyatı beklenenden fazla yükseldi.",
    "Tahminlerin üzerinde yükselen bakır fiyatı rekor kırdı.",
])
def test_a_movement_that_only_mentions_an_expectation_is_still_a_movement(db, monkeypatch, quote):
    assert len(one_move(db, monkeypatch, quote).findings.moves) == 1


@pytest.mark.parametrize("reason", ["forecast_wording", "allegation_wording"])
def test_a_claim_worded_as_forecast_or_rumour_earns_no_points_for_having_happened(reason):
    claim = {**scenarios.said("Grev.", "copper", cause="other"), "verdict": "accepted", "reasons": [], "reading": "stated",
             "subjects": [{"type": "commodity", "name": "copper", "key": "commodity:copper", "counted": True}]}
    assert developments._score([claim], 1, False) - developments._score([{**claim, "reasons": [reason]}], 1, False) == 2


def test_three_developments_by_default(db, monkeypatch):
    scenarios.geopolitical(db, monkeypatch)
    found = built(db)
    assert Options().top == 3 and len(found.findings.developments) == 3
    assert "İNCELENMEYE DEĞER 3 GELİŞME" in render(found, Options()) and found.findings.hidden >= 1


def stored(quote, number, **changes):
    """A copper price observation as the digest reads it, with no reason stored on it."""
    claim = scenarios.said(quote, "copper", kind="observation", effect="none", cause=None, metric="price", change="up",
                           reading="stated", source_name="Örnek Borsa", source_class="primary")
    return {**claim, "id": number, "verdict": "accepted", "reasons": [],
            "subjects": [{"type": "commodity", "name": "copper", "key": "commodity:copper", "evidence": "quote", "counted": True}],
            **changes}


def test_ranking_lead_and_confidence_read_the_same_status_as_the_signals():
    ahead, done = stored("Bakır fiyatı yükselecek.", 1), stored("Bakır fiyatı yükseldi.", 2, source_class="secondary")
    assert impacts.status(ahead) == "forecast"
    assert not developments._happened(ahead) and developments._happened(done)
    plain = {**ahead, "source_class": "none"}
    assert developments._score([plain], 1, False) == 0                             # no points for having happened
    assert developments._score([{**done, "source_class": "none"}], 1, False) == 2
    assert developments._lead([ahead, done]) is done                               # although its source is the weaker one
    assert developments._confidence(ahead) == "düşük" and developments._confidence(done) == "orta"


def test_a_move_put_ahead_is_rendered_only_as_a_forecast(db, monkeypatch):
    text = render(one_move(db, monkeypatch, "Bakır fiyatı yükselecek."), Options())
    assert MOVEMENTS not in text
    assert "Tahmin:\n• kaynak adı yok: “Bakır fiyatı yükselecek.”" in text


def test_a_fall_of_another_asset_does_not_make_the_forecast_a_movement(db, monkeypatch):
    quote = "Nikel fiyatı düştü, bakır fiyatı yükselecek."
    text = render(one_move(db, monkeypatch, quote), Options())          # the claim is about the copper
    assert MOVEMENTS not in text
    assert f"Tahmin:\n• kaynak adı yok: “{quote}”" in text
