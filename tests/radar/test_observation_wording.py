"""The wording of a seen price move: a move put ahead or only rumoured is not one that was seen. Made-up sentences."""

import pytest

from shared.radar import checks, impacts, wording


def seen(quote, **changes):
    """A price observation as it is stored, said by the model to have happened."""
    base = {"id": 1, "kind": "observation", "attribution": "fact", "state": "happened", "reading": "stated", "effect": "none",
            "metric": "price", "change": "up", "quote": quote, "verdict": "accepted", "reasons": [], "source_name": "Örnek Borsa",
            "source_class": "primary",
            "subjects": [{"type": "commodity", "name": "copper", "key": "commodity:copper", "role": "subject", "evidence": "quote"}]}
    return {**base, **changes}


AHEAD = ["Bakır fiyatı yükselecek.", "Bakır fiyatı gelecek hafta gerileyecek.", "Bakır fiyatının yükselmesi bekleniyor.",
         "Bakır fiyatı yüzde 5 daha yükselebilir.", "Bakır fiyatında yükseliş tahmin ediliyor.",
         "Bakırda yükselişin devam edebileceği belirtildi."]
RUMOURED = ["Bakır fiyatının yüzde 5 yükseldiği iddia ediliyor."]
SEEN = ["Bakır fiyatı yüzde 2 yükseldi.", "Faiz indirimi beklentisiyle bakır fiyatı yüzde 1 yükseldi.",
        "Arz endişesiyle bakır fiyatı yüzde 2 yükseldi.", "Açıklanacak veri öncesinde bakır fiyatı geriledi.",
        "Bakır fiyatı beklenenden fazla düştü.", "Tahminlerin üzerinde yükselen bakır fiyatı rekor kırdı.",
        "Bakır fiyatı yüzde 2 yükseldi, yükselişin sürmesi bekleniyor.",
        "Bakır fiyatı geriliyor ve düşüşün sürebileceği belirtiliyor."]


@pytest.mark.parametrize("quote, status, reason", [(q, "forecast", "forecast_wording") for q in AHEAD]
                         + [(q, "allegation", "allegation_wording") for q in RUMOURED])
def test_a_move_that_was_not_seen_is_no_observed_signal(quote, status, reason):
    claim = seen(quote)
    assert reason in wording.reasons(claim)                                        # a new claim is flagged when it is stored
    assert impacts.status(claim) == status and impacts.confidence(claim) == "low"  # one stored earlier is read the same way
    columns = impacts.price_signals(impacts.impacts([claim])).get("commodity:copper", {})
    assert "observed" not in columns
    assert columns == ({"forecast": "positive"} if status == "forecast" else {})


@pytest.mark.parametrize("quote", SEEN)
def test_a_move_that_was_seen_stays_observed(quote):
    claim = seen(quote, change="down" if "düş" in quote or "geril" in quote else "up")
    assert not {"forecast_wording", "allegation_wording"} & set(wording.reasons(claim))
    assert impacts.status(claim) == "confirmed" and impacts.confidence(claim) == "high"
    assert "observed" in impacts.price_signals(impacts.impacts([claim]))["commodity:copper"]


def test_only_price_observations_said_as_fact_are_read_this_way():
    for changes in ({"kind": "figure"}, {"metric": None}, {"attribution": "opinion"}):
        assert wording.observed_wording(seen("Bakır fiyatı yükselecek.", **changes)) == []


def test_the_stored_claim_is_flagged():
    quote = "Bakır fiyatının gelecek hafta yükselmesi bekleniyor."
    claim = checks.finish(checks.check_claim(seen(quote), 1, "price_only", quote, "2026-12-27"))
    assert claim["verdict"] == "flagged" and "forecast_wording" in claim["reasons"]


def of(name, quote, change):
    subject = {"type": "commodity", "name": name, "key": f"commodity:{name}", "role": "subject", "evidence": "quote"}
    return seen(quote, change=change, subjects=[subject])


@pytest.mark.parametrize("name, change, quote, status", [
    ("copper", "up", "Nikel fiyatı düştü, bakır fiyatı yükselecek.", "forecast"),
    ("nickel", "down", "Nikel fiyatı düştü, bakır fiyatı yükselecek.", "confirmed"),
    ("copper", "up", "Bakır fiyatı yükselecek ancak nikel fiyatı düştü.", "forecast"),
    ("copper", "down", "Nikel fiyatı yükselecek; bakır fiyatı geriledi.", "confirmed"),
    ("copper", "up", "Nikel gerilerken bakır yükselebilir.", "forecast"),
    ("copper", "up", "Nikel fiyatı düştü, bakır fiyatı, analistlere göre, yükselecek.", "forecast"),
    ("copper", "up", "Bakır fiyatı dün geriledi, bakır fiyatı yarın yükselecek.", "forecast"),
    ("copper", "down", "Bakır fiyatı dün geriledi, bakır fiyatı yarın yükselecek.", "confirmed"),
])
def test_only_the_clause_about_the_claimed_move_is_read(name, change, quote, status):
    assert impacts.status(of(name, quote, change)) == status
