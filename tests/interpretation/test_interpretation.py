"""Agent 5 on made-up posts with a scripted model. These tests show that the code keeps its rules; how well a real model searches, reads and
interprets is not tested here."""

import json
from collections import Counter

import pytest

from agents.interpretation import __main__ as cli
from agents.interpretation import ask, prompts, render
from shared import config
from shared.radar import find
from shared.radar.executor import Answer, Failed, QuotaExhausted
from tests.radar.helpers import article

SETTINGS = {"max_sifted": 100, "max_read": 10, "max_chars": 8000}
QUESTION = "Çin'de kömür üretimi neden kesiliyor?"
NAMES = {id(schema): name for name, schema in (
    ("plan", prompts.PLAN_SCHEMA), ("more", prompts.MORE_SCHEMA), ("sift", prompts.SIFT_SCHEMA), ("pick", prompts.PICK_SCHEMA),
    ("read", prompts.READ_SCHEMA), ("check", prompts.CHECK_SCHEMA), ("interpret", prompts.INTERPRET_SCHEMA))}


class Model:
    """Answers each kind of question with what the test gives: a value, or a function of the payload. Keeps what it was asked."""

    def __init__(self, **answers):
        everything = lambda p: {"posts": [{"n": x["n"], "related": "yes"} for x in p["posts"]]}          # noqa: E731
        supported = lambda p: {"claims": [{"id": c["id"], "reason": "stated", "supported": "yes"} for c in p["claims"]]}   # noqa: E731
        self.answers = {"plan": plan([["kömür*"], ["maden*"]]), "more": {"searches": []}, "sift": everything,
                        "pick": lambda p: {"read": [x["n"] for x in p["posts"]][::-1]}, "read": read([]), "check": supported,
                        "interpret": thought(), **answers}
        self.asked: list[tuple[str, dict]] = []

    def problem(self):
        return None

    def ask(self, system, payload, max_tokens, *, schema, run=None, conn=None):
        name, payload = NAMES[id(schema)], json.loads(payload)
        self.asked.append((name, payload))
        said = self.answers[name]
        said = said(payload) if callable(said) else said
        if isinstance(said, Exception):
            raise said
        return Answer(said if isinstance(said, str) else json.dumps(said, ensure_ascii=False), "test:model", 1000, output_tokens=100)

    def payloads(self, name):
        return [payload for asked, payload in self.asked if asked == name]


def plan(*searches, since=None, until=None):
    return {"since": since, "until": until, "searches": [{"groups": list(groups)} for groups in searches]}


def claim(number, post, quote, statement, kind="fact", holder=None):
    return {"id": number, "post": post, "quote": quote, "kind": kind, "holder": holder, "statement": statement}


def read(claims, conflicts=()):
    return {"claims": claims, "conflicts": [{"claims": list(c)} for c in conflicts]}


def thought(*items, answerable="yes", missing=None):
    return {"answerable": answerable, "missing": missing, "items": list(items)}


def item(based_on, text="Arz daralıyor olabilir.", wrong_if="Üretim verisi düşmezse."):
    return {"based_on": based_on, "text": text, "wrong_if": wrong_if}


@pytest.fixture
def posts(db):
    """1–3 answer the question, 1 and 2 disagree; 4 has a view; 5 names no coal; 6 is older."""
    day = "2026-12-20T09:00:00Z"
    article(db, 1, title="Shanxi'de kömür madenleri durdu", published=day, companies=("Uydurma Kömür",),
            body="Kaza sonrası bölgede 12 maden kapatıldı.\nYetkililer üretimin yüzde 8 azaldığını söyledi.")
    article(db, 2, title="Kömür madenlerinde üretim sürüyor", published=day, body="Bölge yönetimi hiçbir madenin kapatılmadığını açıkladı.")
    article(db, 3, title="Kömür için denetim", published=day, body="Kömür madenlerinde güvenlik denetimleri ocak ayında başlayacak.")
    article(db, 4, title="Kömür fiyatı", published=day, body="Örnek Banka, maden kesintilerinin bahara kadar sürmesini bekliyor.")
    article(db, 5, title="Galeride göçük", published=day, body="Shanxi'de göçük sonrası ocak boşaltıldı, sevkiyat aksadı.")
    article(db, 6, title="Kömür madeni açıldı", published="2026-10-01T09:00:00Z", body="Yeni maden üretime başladı.")
    return find.open_archive()


def stages(result):
    return dict(Counter(post["stage"] for post in result.trail.values()))


def go(archive, model, **more):
    return ask.answer(QUESTION, archive, model, {**SETTINGS, **more.pop("settings", {})}, today="2026-12-27", **more)


CLOSED = claim(1, 1, "Kaza sonrası bölgede 12 maden kapatıldı.", "Shanxi'de kaza sonrası 12 maden kapatıldı.")
OPEN = claim(2, 2, "Bölge yönetimi hiçbir madenin kapatılmadığını açıkladı.", "Yönetim hiçbir madenin kapatılmadığını açıkladı.")
VIEW = claim(3, 4, "Örnek Banka, maden kesintilerinin bahara kadar sürmesini bekliyor.",
             "Örnek Banka kesintilerin bahara kadar sürmesini bekliyor.", "forecast", "Örnek Banka")


# --- searching

@pytest.mark.parametrize("word, expected", [
    ("kömür*", '"kömür" *'), ("Çin", '"Çin"'), ("ab*", '"ab"'), ("first solar*", '"first solar" *'), ('x" OR NEAR(', '"x OR NEAR"'), ("*", None)])
def test_a_word_can_never_become_search_language(posts, word, expected):
    assert ask.term(word) == expected
    if expected:
        posts.find([expected])


def test_words_the_archive_lacks_are_left_out_and_a_search_without_a_known_idea_too(posts):
    result = go(posts, Model(plan=plan([["kömür*", "linyit*"], ["maden*"]], [["kömür*"], ["zeppelin*"]], [["kömür*", "linyit*"], ["maden*"]])))
    assert [s["search"] for s in result.searches] == ['("kömür" *) AND ("maden" *)']
    assert result.unknown_words == ["linyit*", "zeppelin*"]


def test_the_second_round_sees_the_first_and_finds_other_words(posts):
    model = Model(more={"searches": [{"groups": [["göçük*"], ["sevkiyat*"]]}]})
    result = go(posts, model)
    (seen,) = model.payloads("more")
    assert {p["n"] for p in seen["posts"]} == {1, 2, 3, 4, 6} and 5 in result.sifted
    assert [s["round"] for s in result.searches] == [1, 2] and result.matched == 6


def test_the_period_comes_from_the_question_or_from_me(posts):
    model = Model(plan=plan([["kömür*"]], since="2026-12-01", until="2026-12-27"))
    assert 6 not in go(posts, model).sifted
    assert set(go(posts, model, since="2026-09-01", until="2026-10-31").sifted) == {6}
    wrong = go(posts, Model(plan=plan([["kömür*"]], since="geçen ay")))
    assert (wrong.since, wrong.until) == (None, None) and 6 in wrong.sifted
    with pytest.raises(find.BadSearch):
        go(posts, model, since="dün")


def test_nothing_found_is_said_and_no_post_is_read(posts):
    model = Model(plan=plan([["zeppelin*"]]))
    text = "\n".join(render.lines(go(posts, model)))
    assert [name for name, _ in model.asked] == ["plan", "more"]
    assert "arşivde eşleşen haber bulunamadı" in text and "YORUM" not in text


# --- limits

def test_at_most_100_in_short_and_10_whole_and_the_rest_is_told(db):
    for n in range(1, 131):
        article(db, n, title=f"Kömür madeni {n}", body="Ocakta olağan bir gün.", published="2026-12-20T09:00:00Z")
    model = Model()
    result = go(find.open_archive(), model)
    assert (result.matched, len(result.sifted), len(result.read)) == (130, 100, 10)
    assert [len(p["posts"]) for p in model.payloads("sift")] == [25] * 4 and len(result.calls) == 8 <= ask.MAX_CALLS
    text = "\n".join(render.lines(result))
    assert "30 eşleşmeye sınır yüzünden bakılmadı." in text and "90 haber daha var" in text
    assert len(result.trail) == 130 and stages(result) == {ask.NOT_SIFTED: 30, ask.NOT_READ: 90, ask.NO_CLAIM: 10}


def test_no_broad_search_pushes_a_narrow_one_out(db):
    for n in range(1, 31):
        article(db, n, title=f"Kömür madeni {n}", body="Olağan.", published="2026-12-20T09:00:00Z")
    article(db, 31, title="Galeride göçük", body="Ocak boşaltıldı.", published="2026-12-20T09:00:00Z")
    result = go(find.open_archive(), Model(more={"searches": [{"groups": [["göçük*"]]}]}), settings={"max_sifted": 5})
    assert 31 in result.sifted


def test_a_post_without_a_verdict_is_not_lost_and_an_invented_number_is_ignored(posts):
    result = go(posts, Model(sift={"posts": [{"n": 1, "related": "no"}, {"n": 999, "related": "yes"}]}))
    assert result.sifted[1] == "no" and 999 not in result.sifted
    assert {p["id"] for p in result.read} == set(result.sifted) - {1}


def test_a_long_post_gives_its_beginning_and_the_part_that_matched():
    text = "Başlangıç. " + "dolgu " * 1000 + "kömür madeni kapandı " + "dolgu " * 1000
    part, cut = ask.shortened(text, "…kömür madeni kapandı…", 1000)
    assert cut and len(part) < 1010 and part.startswith("Başlangıç.") and "kömür madeni kapandı" in part
    assert ask.shortened("kısa", None, 1000) == ("kısa", False)


# --- the news part

def test_only_claims_that_pass_every_gate_are_shown(posts):
    good = CLOSED
    bad = [claim(2, 1, "Bölgede yüzlerce maden kapatıldı.", "Yüzlerce maden kapatıldı."),                     # invented quote
           claim(3, 1, good["quote"], "Shanxi'de 15 maden kapatıldı."),                                        # another number
           claim(4, 77, good["quote"], "Bir maden kapatıldı."),                                                # a post not read
           claim(5, 4, VIEW["quote"], "Kesintilerin bahara kadar sürmesi bekleniyor.", "forecast", None),      # nobody's forecast
           claim(6, 4, VIEW["quote"], "Hayali Banka bunu bekliyor.", "forecast", "Hayali Banka"),
           claim(7, 3, "Kömür madenlerinde güvenlik denetimleri ocak ayında başlayacak.", "Kömür üretimi düştü.")]    # quote true, meaning not
    model = Model(read=read([good, *bad]), check=lambda p: {"claims": [
        {"id": c["id"], "reason": "x", "supported": "partly" if c["id"] == 7 else "yes"} for c in p["claims"]]})
    result = go(posts, model)
    assert [c["statement"] for c in result.claims] == [good["statement"]]
    assert [c["problem"] for c in result.dropped_claims] == ["quote_missing", "number_not_in_quote", "post_unknown", "holder_not_in_post",
                                                             "holder_not_in_post", "not_supported"]
    text = "\n".join(render.lines(result))
    assert "6 iddia kontrolden geçmediği için çıkarıldı." in text and "üretimi düştü" not in text
    assert good["quote"] in text and "https://www.emtiadefteri.com/yazi-1/" in text


def test_a_claim_the_second_look_does_not_mention_is_dropped(posts):
    result = go(posts, Model(read=read([CLOSED]), check={"claims": []}))
    text = "\n".join(render.lines(result))
    assert not result.claims and "1 iddia bulundu, hiçbiri kontrolden geçmedi" in text and "cevabı yok" not in text


def test_whether_the_question_is_answered_is_judged_on_the_claims_that_are_left(posts):
    """Ten claims proposed, nine removed: the one left does not make an answer."""
    others = [claim(n, 1, CLOSED["quote"], f"Başka iddia {'a' * n}.") for n in range(2, 11)]
    model = Model(read=read([CLOSED, *others]), check=lambda p: {"claims": [
        {"id": c["id"], "reason": "x", "supported": "yes" if c["id"] == 1 else "no"} for c in p["claims"]]},
        interpret=lambda p: thought(item([1]), answerable="partly" if len(p["claims"]) == 1 else "yes", missing="Neden yazılmamış."))
    result = go(posts, model)
    assert (len(result.claims), len(result.dropped_claims), result.answerable) == (1, 9, "partly")
    text = "\n".join(render.lines(result))
    assert "yalnız kısmen" in text and "9 iddia" in text and "Neden yazılmamış." in text


def test_where_every_post_was_lost_is_recorded_without_its_text(posts):
    lost = claim(2, 4, "Bu alıntı haberde yok, uyduruldu.", "Uydurma.")
    model = Model(plan=plan([["kömür*"]], [["maden*"]]), read=read([CLOSED, lost]), sift=lambda p: {"posts": [
        {"n": x["n"], "related": "no" if x["n"] == 3 else "yes"} for x in p["posts"]]})
    result = go(posts, model)
    assert {n: post["stage"] for n, post in result.trail.items()} == {
        1: ask.SHOWN, 2: ask.NO_CLAIM, 3: ask.UNRELATED, 4: ask.REMOVED, 6: ask.NO_CLAIM}
    assert result.trail[1] == {"stage": ask.SHOWN, "day": "2026-12-20", "searches": [1, 2]}
    assert stages(go(posts, Model(), settings={"max_read": 1})) == {ask.NOT_READ: 4, ask.NO_CLAIM: 1}


def test_a_shortened_post_is_never_told_as_read_whole(posts):
    text = "\n".join(render.lines(go(posts, Model(), settings={"max_chars": 60})))
    assert "5 haber okundu. Okunanlardan" in text and "yalnız bir bölümü okundu" in text and "tamamı" not in text
    assert "bölümü" not in "\n".join(render.lines(go(posts, Model())))


def test_the_second_look_sees_the_sentences_around_the_quote(posts):
    model = Model(read=read([claim(1, 1, "Yetkililer üretimin yüzde 8 azaldığını söyledi.", "Üretim yüzde 8 azaldı.")]))
    go(posts, model)
    (seen,) = model.payloads("check")
    assert "yüzde 8" in seen["claims"][0]["around"] and seen["claims"][0]["title"] == "Shanxi'de kömür madenleri durdu"


def test_both_sides_of_a_conflict_are_shown_and_nobody_decides(posts):
    result = go(posts, Model(read=read([VIEW, CLOSED, OPEN], conflicts=[(1, 2), (1, 99)])))
    assert result.conflicts == [[2, 3]]                                    # numbered as shown, one-sided group left out
    text = "\n".join(render.lines(result))
    assert "karar verilmedi" in text and "[2] 2026-12-20 ↔ [3] 2026-12-20" in text and "(tahmin: Örnek Banka)" in text


@pytest.mark.parametrize("lost", [OPEN, {**OPEN, "quote": "Bu alıntı haberde yok, uyduruldu."}])
def test_a_conflict_whose_other_side_was_removed_is_still_told(posts, lost):
    model = Model(read=read([CLOSED, lost], conflicts=[(1, 2)]), interpret=thought(item([1])), check=lambda p: {"claims": [
        {"id": c["id"], "reason": "x", "supported": "yes" if c["id"] == 1 else "partly"} for c in p["claims"]]})
    result = go(posts, model)
    text = "\n".join(render.lines(result))
    assert not result.conflicts and model.payloads("interpret")[0]["disputed"] == [1]
    assert "DİKKAT: [1] ile çelişen bir haber daha vardı." in text and "https://www.emtiadefteri.com/yazi-2/" in text
    assert OPEN["statement"] not in text                                   # the removed claim itself is not repeated as news


def test_no_answer_in_the_news_is_an_answer_and_gets_no_interpretation(posts):
    model = Model(read=read([CLOSED]), interpret=thought(item([1]), answerable="no", missing="Kesintinin nedeni yazılmamış."))
    result = go(posts, model)
    text = "\n".join(render.lines(result))
    assert result.answerable == "no" and not result.interpretation
    assert "Okunan haberlerde bu sorunun cevabı yok." in text and "SORUYU CEVAPLAMAYAN" in text and "Kesintinin nedeni" in text
    assert "YORUM" not in text
    nothing = Model(read=read([]))
    assert "cevabı yok" in "\n".join(render.lines(go(posts, nothing))) and not nothing.payloads("interpret")


def test_a_trend_needs_a_comparison_in_the_news():
    """Only the instructions can carry this rule; the test keeps them from losing it."""
    assert "only if the post itself makes that comparison" in prompts.READ and "a comparison or a trend the text does not give" in prompts.CHECK
    assert "no comparable data for a trend" in prompts.INTERPRET


# --- the interpretation part

def test_the_interpretation_sees_checked_claims_and_never_a_post(posts):
    model = Model(read=read([CLOSED, claim(2, 1, "Uydurma alıntı burada duruyor.", "Uydurma.")]), interpret=thought(item([1])))
    result = go(posts, model)
    (seen,) = model.payloads("interpret")
    assert set(seen) == {"question", "conflicts", "disputed", "claims"} and [c["statement"] for c in seen["claims"]] == [CLOSED["statement"]]
    assert "Yetkililer" not in json.dumps(seen, ensure_ascii=False) and len(result.interpretation) == 1
    lines = render.lines(result)
    assert lines.index("AGENT 5'İN YORUMU (haber değil, çıkarım)") > lines.index("HABERLER NE DİYOR")
    assert "    Dayanak: [1]" in lines and "    Yanlışlar: Üretim verisi düşmezse." in lines


@pytest.mark.parametrize("bad, problem", [
    (item([]), "no_basis"), (item([9]), "no_basis"), (item([3], wrong_if=" "), "incomplete"),
    (item([1]), "one_side_of_a_conflict"), (item([1, 2], "Arz yüzde 20 daralabilir."), "number_not_in_basis"),
    (item([3], "Uydurma Kömür kazançlı çıkabilir."), "single_company"), (item([3], "Kömür için alım tavsiyesi verilebilir."), "advice")])
def test_an_interpretation_that_breaks_a_rule_is_dropped(posts, bad, problem):
    result = go(posts, Model(read=read([CLOSED, OPEN, VIEW], conflicts=[(1, 2)]), interpret=thought(bad, item([1, 2, 3]))))
    assert [i["problem"] for i in result.dropped_items] == [problem] and [i["based_on"] for i in result.interpretation] == [[1, 2, 3]]
    assert "1 yorum kurallara uymadığı için çıkarıldı." in "\n".join(render.lines(result))


# --- the command

def test_the_command_answers_records_and_changes_nothing_in_the_database(posts, db, tmp_path, capsys):
    before = "\n".join(db.iterdump())
    file = tmp_path / "record.json"
    model = Model(read=read([CLOSED]), interpret=thought(item([1])))
    assert cli.main([QUESTION, "--record", str(file)], model) == 0
    out = capsys.readouterr().out
    assert out.startswith("AGENT 5\nSoru: ") and "HABERLER NE DİYOR" in out and "token" in out
    assert json.loads(file.read_text())["claims"][0]["post"] == 1 and "\n".join(db.iterdump()) == before


@pytest.mark.parametrize("answers, expected", [
    ({"read": QuotaExhausted("limit")}, "kotası doldu"), ({"read": Failed("broken")}, "yarım cevap gösterilmiyor"),
    ({"plan": "not json"}, "yarım cevap gösterilmiyor"), ({"sift": {"posts": [{"n": "1", "related": "yes"}]}}, "yarım cevap gösterilmiyor")])
def test_a_failure_shows_no_half_answer(posts, capsys, answers, expected):
    assert cli.main([QUESTION], Model(**answers)) == 1
    out = capsys.readouterr().out
    assert expected in out and "HABERLER" not in out


def test_with_the_gate_closed_nothing_is_asked(posts, capsys):
    assert config.settings()["radar"]["enrich"]["codex"]["usage_confirmed"] is False
    assert cli.main([QUESTION]) == 1
    assert "Soru sorulmadı" in capsys.readouterr().out


def test_a_record_never_lands_in_the_repository_or_on_an_old_file(posts, tmp_path, capsys):
    model, old = Model(), tmp_path / "old.json"
    old.write_text("x")
    for path in (config.ROOT / "record.json", old, tmp_path / "missing" / "r.json"):
        assert cli.main([QUESTION, "--record", str(path)], model) == 1
    assert not model.asked and old.read_text() == "x"


@pytest.mark.parametrize("argv", [[], ["  "], ["--from", "2026-12-01"], ["soru", "--from"], ["soru", "--db", "x"]])
def test_a_wrong_command_shows_the_usage(argv, capsys):
    assert cli.main(argv, Model()) == 2 and "usage" in capsys.readouterr().out
