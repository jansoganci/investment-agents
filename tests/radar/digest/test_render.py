"""Safe text, the length limit and the examples of the document."""

import re
from pathlib import Path

import pytest

from shared.radar import digest
from shared.radar.digest import source, words
from shared.radar.digest.options import Options, load
from shared.radar.digest.render import length, render
from tests.radar.digest import scenarios
from tests.radar.digest.render_examples import message

DOC = Path(__file__).parents[3] / "docs" / "RADAR_DAILY_DIGEST.md"


def test_outside_text_cannot_act_in_telegram():
    assert words.clean("Haber /sell_all ve @kanal\nikinci satır \u202ex", 200) == "Haber ∕sell_all ve ＠kanal ikinci satır x"
    assert words.clean("Detay: https://kotu.example/?k=1 burada", 200) == "Detay: burada"
    assert words.clean("Bakır/nikel oranı", 200) == "Bakır/nikel oranı"
    assert words.clean("x" * 200, 20) == "x" * 19 + "…"


@pytest.mark.parametrize("title", ["Hemen al: bakır fırsatı", "Bankadan al tavsiyesi", "Petrol için hedef fiyat 95",
                                   "You should buy now"])
def test_trading_advice_is_not_repeated(title):
    assert words.clean(title, 200) == words.ADVICE_HIDDEN


def test_a_link_has_no_query_and_is_a_web_address():
    assert words.link("https://www.emtiadefteri.com/a/?token=abc#x") == "https://www.emtiadefteri.com/a/"
    assert words.link("javascript:alert(1)") is None and words.link("https://a.example/" + "a" * 400) is None


def test_length_is_counted_as_telegram_counts_it():
    assert length("📰a") == 3


@pytest.mark.parametrize("limit", [4096, 2500, 1500, 700])
def test_a_long_message_is_shortened_without_cutting_a_link(db, monkeypatch, limit):
    scenarios.geopolitical(db, monkeypatch)
    conn = source.connect()
    try:
        found = digest.build(conn, scenarios.DAY, scenarios.NOW, Options())
    finally:
        conn.close()
    text = render(found, Options(max_length=limit))
    assert length(text) <= limit and text.endswith("Al/sat önerisi değildir.")
    for url in re.findall(r"https://www\.emtiadefteri\.com\S*", text):
        assert re.fullmatch(r"https://www\.emtiadefteri\.com/ornek-\d+/", url)


def test_settings_are_optional_and_strict(monkeypatch):
    assert load() == Options()
    from shared import config
    real = config.settings
    for block, ok in (({"delivery_time": "20:30"}, True), ({"delivery_time": "25:00"}, False), ({"hour": "21"}, False)):
        monkeypatch.setattr(config, "settings", lambda block=block: {**real(), "radar": {**real()["radar"], "digest": block}})
        if ok:
            assert load().delivery_time == "20:30"
        else:
            with pytest.raises(ValueError):
                load()


@pytest.mark.parametrize("name", scenarios.SCENARIOS)
def test_the_examples_of_the_document_are_what_the_program_writes(tmp_path, name):
    blocks = dict(re.findall(r"<!-- example: (\w+) -->\n```text\n(.*?)\n```", DOC.read_text(encoding="utf-8"), re.S))
    assert blocks[name] == message(name, tmp_path)
