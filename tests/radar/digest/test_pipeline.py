"""The digest on what the real enrichment writes: `extract.v3` through the program's own code, with a fake model."""

from agents.eye.tags import SecList
from shared import runlog
from shared.radar import enrich
from tests.radar.digest import scenarios
from tests.radar.digest.scenarios import at, post
from tests.radar.digest.test_content import built
from tests.radar.test_enrich import Model, answer, claim, fake, subject

STRIKE = "Kurgu Madencilik, Örnek sahasında bakır üretimini grev nedeniyle 10 gün durdurdu."
LOSS = "Örnek sahasındaki grev yüzünden günlük 450 ton bakır kaybı yaşandığı açıklandı."
CONCLUDED = "Nikel tarafında işler karışık görünüyor."


def test_stored_claims_and_events_reach_the_digest(db, monkeypatch):
    clocks = scenarios.Clock(monkeypatch)
    scenarios.switches(monkeypatch)
    scenarios.tags(db)
    post(db, 1, STRIKE, title="Bakır üretimi durdu", tags=["Bakır"])
    post(db, 2, LOSS, hour=13, title="Sahada kayıp büyüyor", tags=["Bakır"])
    post(db, 3, CONCLUDED, hour=13, title="Nikel notu", tags=["Nikel"])
    fake(monkeypatch, Model({
        STRIKE: answer(claim(STRIKE)),
        LOSS: answer(claim(LOSS, value_text="450 ton")),
        CONCLUDED: answer(claim(CONCLUDED, reading="inferred", subjects=[subject("nickel", "Nikel")], source_name=None,
                                source_class="none", anchor=None, country=None)),
    }, link="development"))
    clocks.set(at(27, 20, 30))
    with runlog.run(enrich.JOB) as run:
        enrich.enrich_pending(db, run, now=at(27, 20, 30), seclist=SecList(lambda: []))
    clocks.set(None)

    found = built(db)
    assert (found.collection.analysable, found.collection.analysed) == (3, 3)
    [copper] = found.findings.developments                                  # the concluded nickel claim earns no place
    assert copper.commodity == "copper" and copper.articles == 2 and copper.quote == STRIKE
    assert [name for name, _ in found.findings.pressure] == ["Bakır"]
