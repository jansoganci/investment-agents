"""What a model is given of a post, on texts small enough to check by eye. Passages come from the real `find`. No real post."""

import json

import pytest

from research_prototypes.agent5_replay import inputs
from research_prototypes.agent5_reranker import texts
from research_prototypes.agent5_reranker.worker import worker
from shared import db as dbmod
from shared.radar import find
from tests.radar.helpers import article

FILL = "Altın fiyatı gün içinde yatay seyretti; yatırımcı faiz kararını bekliyor. "
COAL = "Çin'in Şanşi eyaletinde KÖMÜR üretimi İŞ güvenliği\n\n  denetimi nedeniyle durduruldu, 12 ocak kapalı"


def archive_of(db, *posts, **kinds):
    for n, (title, body) in enumerate(posts, 1):
        article(db, n, title=title, body=body, published=f"2026-12-{n:02d}T09:00:00Z", cut=n in kinds.get("cut", ()))
    return find.Archive(dbmod.connect_readonly())


def hits(archive, *searches):
    record = inputs.Record("q", "2026-12-01", "2026-12-30", {}, [{"round": 1, "search": s, "found": 0} for s in searches], 0, {}, {}, [], [], [], [])
    return texts.hits(archive, record, [[r["id"] for r in archive.find([s], since="2026-12-01", until="2026-12-30").results] for s in searches])


def prepared(archive, *searches, post=1):
    return texts.prepare(archive.posts[post], hits(archive, *searches)[post])


# --- finding the passage again

def test_a_passage_is_found_in_the_posts_own_letters_across_its_own_gaps(db):
    body = FILL * 30 + COAL + ". " + FILL * 30
    archive = archive_of(db, ("Altın bülteni", body))
    text = prepared(archive, "komur*")                                          # the index knows no "Ö", "Ş" or "İ"
    assert text.rule == "best_search" and text.body in body and "KÖMÜR üretimi İŞ güvenliği\n\n  denetimi" in text.body
    assert "KÖMÜR" in text.body[slice(*text.match)] and len(text.body) <= texts.SIZE


def test_marks_of_the_cut_are_not_part_of_the_text_but_the_posts_own_dots_are():
    assert texts.locate("…kömür ocağı…", "bir kömür  ocağı iki") == (4, 16, False)
    body = "önce … kömür … sonra kömür"
    start, end, _ = texts.locate("… kömür …", body)
    assert body[start:end] == "… kömür …"


@pytest.mark.parametrize("passage", ["komur ocagi", "KÖMÜR OCAĞI", "kömür, ocağı", "kömür ocağı açık", "…", "", " "])
def test_nothing_is_guessed_when_the_passage_is_not_there(passage):
    assert texts.locate(passage, "bir kömür ocağı iki") is None


def test_signs_with_a_meaning_in_a_pattern_are_only_signs():
    assert texts.locate("(%3.5) [kömür]* +", "x (%3.5)\t[kömür]* + y") == (2, 19, False) and texts.locate("3.5", "315") is None


# --- which passage

def test_the_search_that_ranks_the_post_highest_gives_the_window(db):
    """Post 1 is second for coal and first for the cave-in, which stands at the other end."""
    body = "kömür " + FILL * 30 + "göçük oldu. " + FILL * 30
    archive = archive_of(db, ("Bülten", body), ("kömür kömür", "kömür"), ("x", "y"))
    by = hits(archive, "kömür*", "göçük*")[1]
    assert [(rank, number) for rank, number, _ in by] == [(1, 2), (2, 1)]
    text = texts.prepare(archive.posts[1], by)
    assert "göçük" in text.body and "kömür" not in text.body and text.rule == "best_search"


def test_of_equal_ranks_the_search_with_the_lower_number_counts(db):
    body = "kömür " + FILL * 30 + "göçük oldu. " + FILL * 30
    archive = archive_of(db, ("Bülten", body))
    assert "kömür" in prepared(archive, "kömür*", "göçük*").body and "göçük" in prepared(archive, "göçük*", "kömür*").body


def test_rank_ten_comes_after_rank_two():
    post = find.Post(1, "2026-12-01", None, "t", "s", "u", None, [], [], "full", "on " + FILL * 30 + "iki " + FILL * 30, set(), set())
    assert "iki" in texts.prepare(post, sorted([(10, 1, "on"), (2, 3, "iki")])).body


def test_a_best_search_that_matched_only_the_title_leaves_it_to_the_next(db):
    body = FILL * 30 + "göçük oldu. " + FILL * 30
    archive = archive_of(db, ("kömür", body), ("x", "göçük göçük"))
    text = prepared(archive, "kömür*", "göçük*")
    assert text.rule == "later_search" and "göçük" in text.body and text.lost_passages == 0


def test_a_post_that_matches_only_in_its_title_gives_its_beginning(db):
    archive = archive_of(db, ("Kömür", FILL * 30))
    text = prepared(archive, "kömür*")
    assert text.rule == "title_only" and (FILL * 30).startswith(text.body) and 800 < len(text.body) <= 900 and text.match == (0, 0)


def test_a_passage_that_is_not_found_again_is_told_and_never_guessed():
    post = find.Post(1, "2026-12-01", None, "t", "s", "u", None, [], [], "full", FILL * 30 + "kömür", set(), set())
    text = texts.prepare(post, [(1, 1, "başka bir metin")])
    assert (text.rule, text.lost_passages) == ("not_located", 1) and post.text.startswith(text.body)
    text = texts.prepare(post, [(1, 1, "başka bir metin"), (4, 2, "…kömür")])
    assert (text.rule, text.lost_passages) == ("later_search", 1) and text.body.endswith("kömür")
    assert texts.count({1: text}, {1: post})["posts_with_a_passage_not_located"] == 1


def test_a_passage_that_stands_twice_gives_its_first_place(db):
    line = "kömür üretimi bugün durdu. "
    body = FILL * 20 + line + FILL * 20 + line + FILL * 20
    text = texts.prepare(find.Post(1, "2026-12-01", None, "t", "s", "u", None, [], [], "full", body, set(), set()), [(1, 1, line.strip())])
    at = body.index(text.body) + text.match[0]
    assert text.repeated and at == body.index(line)


# --- the window

@pytest.mark.parametrize("length, rule", [(899, "whole_text"), (900, "whole_text"), (901, "best_search")])
def test_the_edge_of_900_characters(db, length, rule):
    body = ("kömür " + FILL * 20)[:length - 1] + "."
    text = prepared(archive_of(db, ("t", body)), "kömür*")
    assert len(body) == length and text.rule == rule and len(text.body) <= 900 and (text.body == body) == (length <= 900)


@pytest.mark.parametrize("before, after", [(0, 60), (60, 0), (30, 30), (1, 60), (60, 1)])
def test_the_matching_part_is_inside_wherever_it_stands(db, before, after):
    body = FILL * before + "kömür ocağı göçtü. " + FILL * after
    text = prepared(archive_of(db, ("t", body)), "göçtü")
    assert "göçtü" in text.body[slice(*text.match)] and text.body in body and 800 < len(text.body) <= 900
    at = body.index(text.body)
    assert (at == 0 or body[at - 1].isspace()) and (at + len(text.body) == len(body) or body[at + len(text.body)].isspace())      # whole words


def test_a_window_never_cuts_into_what_it_is_for_and_keeps_its_size():
    for text, start, end in (("a" * 3000, 1500, 1520), ("a" * 3000, 0, 5), ("a" * 3000, 2990, 3000), ("ab " * 1000, 1501, 1700)):
        a, b = worker.window(text, start, end, 900)
        assert 0 <= a <= start and end <= b <= len(text) and b - a <= 900
    a, b = worker.window("x" * 5000, 1000, 3000, 900)
    assert b - a == 900 and 1000 < a and b < 3000


def test_posts_without_text_and_posts_read_in_part(db):
    archive = archive_of(db, ("kömür", ""), ("kömür", "   \n "), ("kömür", None), ("kömür", "kömür, kalanı okunamadı"), cut=(3, 4))
    chosen = {n: prepared(archive, "kömür*", post=n) for n in range(1, 5)}
    assert [t.rule for t in chosen.values()] == ["no_text"] * 3 + ["whole_text"] and all(chosen[n].body == "" for n in (1, 2, 3))
    told = texts.count(chosen, archive.posts)
    assert told["partly_readable_posts"] == 2 and told["rules"]["no_text"] == 3 and sum(told["rules"].values()) == told["documents"] == 4


def test_searches_that_give_other_posts_now_stop_everything(db):
    archive = archive_of(db, ("kömür", "kömür"), ("kömür", "kömür"))
    record = inputs.Record("q", "2026-12-01", "2026-12-30", {}, [{"round": 1, "search": "kömür*", "found": 2}], 0, {}, {}, [], [], [], [])
    for other in ([1], [1, 2, 3], [1, 2]):
        with pytest.raises(inputs.NotMeasurable, match="other posts"):
            texts.hits(archive, record, [other])


# --- what leaves

def test_only_title_text_and_a_made_up_name_leave(db):
    archive = archive_of(db, ("Kömür", "kömür ocağı"), ("Kömür", "kömür limanı"))
    found = hits(archive, "kömür*", "liman*")
    names = texts.references(found)
    pairs = texts.pairs({n: texts.prepare(archive.posts[n], found[n]) for n in found}, names)
    assert all(set(p) == {"ref", "title", "body", "match"} for p in pairs) and sorted(p["ref"] for p in pairs) == ["c0001", "c0002"]
    said = json.dumps(pairs, ensure_ascii=False)
    assert not [s for s in ("http", "emtia", "Copper", "2026", "rank", "related") if s in said]


def test_the_made_up_names_do_not_follow_the_numbers_and_stay_the_same():
    names = texts.references(range(1000, 1265))
    assert names == texts.references(reversed(range(1000, 1265))) and len(set(names.values())) == 265
    assert [n for n, _ in sorted(names.items(), key=lambda x: x[1])] != sorted(names)


# --- the limit of tokens

def words(question, document):
    return 3 + len(question.split()) + len(document.split())


def pair(body, match, title="Başlık burada"):
    return {"title": title, "body": body, "match": match}


def test_a_text_that_fits_is_left_alone_up_to_the_last_token():
    body = " ".join(["söz"] * 10)
    assert worker.fit("bir soru", pair(body, (0, 3)), words, 17) == (f"Başlık burada\n{body}", 17, False, False)
    document, n, cut, lost = worker.fit("bir soru", pair(body, (0, 3)), words, 16)
    assert (n, cut, lost) == (16, True, False) and document.startswith("Başlık burada\nsöz")


@pytest.mark.parametrize("place", [0, 50, 99])
def test_what_is_cut_away_stands_furthest_from_the_matching_part(place):
    body = " ".join("KÖMÜR" if i == place else f"söz{i}" for i in range(100))
    at = body.index("KÖMÜR")
    document, n, cut, lost = worker.fit("bir soru", pair(body, (at, at + 5)), words, 30)
    assert "KÖMÜR" in document and 25 <= n <= 30 and cut and not lost and document.split("\n", 1)[1] in body


def test_a_matching_part_that_cannot_stay_whole_is_told():
    body = " ".join(f"söz{i}" for i in range(100))
    _, n, cut, lost = worker.fit("bir soru", pair(body, (0, len(body))), words, 30)
    assert n <= 30 and cut and lost


def test_the_question_and_the_title_are_never_shortened():
    with pytest.raises(worker.Problem, match="input_too_long"):
        worker.fit("çok uzun bir soru " * 10, pair("kömür", (0, 5)), words, 30)
    document, n, cut, lost = worker.fit("bir soru", pair("kömür " * 9, (0, 5)), words, 7)          # room for the title alone
    assert (document, n, cut, lost) == ("Başlık burada\n", 7, True, True)


def test_a_tokenizer_whose_count_does_not_grow_evenly_is_still_kept_to_the_limit():
    uneven = lambda q, d: 3 + len(d) // 4 + (20 if len(d) % 7 == 0 else 0)                           # noqa: E731
    for limit in range(40, 90):
        document, n, _, _ = worker.fit("s", pair("kömür ocağı " * 50, (120, 131)), uneven, limit)
        assert n == uneven("s", document) <= limit


# --- one score for each text of each batch

class Batches:
    """A model that answers each batch with what the test gives, and keeps what it was asked."""
    about: dict = {}

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def length(self, question, document):
        return 1

    def score(self, question, documents):
        self.asked.append(documents)
        return self.answers.pop(0)


def four(model, texts_given=4):
    request = {"protocol": 1, "model": {}, "max_tokens": 9, "batch_size": 2, "question": "s", "pairs": [
        {"ref": f"c{n}", "title": "", "body": "x", "match": [0, 0]} for n in range(1, texts_given + 1)]}
    return worker.answer(request, lambda _: model, True)


def test_every_batch_gives_its_own_scores():
    assert [s["score"] for s in four(Batches([1.0, 2.0], [3, 4.5]))["scores"]] == [1.0, 2.0, 3, 4.5]
    assert [s["score"] for s in four(Batches([1.0, 2.0], [3.0]), 3)["scores"]] == [1.0, 2.0, 3.0]                     # the last batch may be smaller


@pytest.mark.parametrize("first, second", [([10], [30, 40, 50]), ([10, 20, 30], [40]), ([], [1, 2, 3, 4]), ([1, 2, 3, 4], [])])
def test_a_score_missing_in_one_batch_is_not_made_up_for_by_one_more_in_the_next(first, second):
    """The sum is right, but the scores would belong to other texts."""
    model = Batches(first, second)
    with pytest.raises(worker.Problem, match="wrong_scores"):
        four(model)
    assert len(model.asked) == 1                                                                 # it stops at the first wrong batch


@pytest.mark.parametrize("wrong", [[1], [1, 2, 3], [], None, 5, "ab", {"a": 1, "b": 2}, [[1], [2]], [1, None], [1, "2"], [1, True], [1, float("nan")],
                                   [float("inf"), 1], [float("-inf"), 1], [1, 10 ** 400]])
def test_a_wrong_batch_is_refused_wherever_it_comes(wrong):
    for answers, asked in (([wrong, [3, 4]], 1), ([[1, 2], wrong], 2)):
        model = Batches(*answers)
        with pytest.raises(worker.Problem, match="wrong_scores"):
            four(model)
        assert len(model.asked) == asked
