"""Word search over the stored posts. Every post is made up."""

import json
import sqlite3

import pytest

from shared.radar import __main__ as cli
from shared.radar import find
from tests.radar.helpers import article, tag


@pytest.fixture
def posts(db):
    """Seven posts; ids 1 to 7."""
    tag(db, "Bakır", "commodity", "copper")
    tag(db, "Altın", "commodity", "gold")
    tag(db, "Örnek Madencilik", "company", "GOLD", 1)
    tag(db, "Bekleyen", "commodity", "tin", status="waiting")
    article(db, 1, title="Bakır arzı daralıyor", body="Örnek ülkede bakır madeni üretimi durdurdu.", tags=("Bakır",), published="2026-12-20T09:00:00Z")
    article(db, 2, title="Piyasa özeti", body="Gün sakin geçti. " * 40 + "BAKIR stoğu\nyeniden azaldı. " + "Başka haber yok. " * 40, tags=("Bakır",),
            published="2026-12-10T09:00:00Z")
    article(db, 3, title="ALTIN geriledi", body="Ons fiyatı düştü.", tags=("Altın",), companies=("Uydurma Çelik",), published="2026-11-30T21:30:00Z")
    article(db, 4, title="Şirket haberi", body="Örnek Madencilik altın üretimini artırdı.", companies=("Örnek Madencilik",),
            published="2026-12-24T09:00:00Z")
    article(db, 5, title="Kömür stokları", body="Çin'in kömür stokları arttı, çeliğe talep zayıf.", tags=("Bekleyen",), published="2026-12-25T09:00:00Z")
    article(db, 6, title="Tarihsiz bakır notu", body="Kısa not.", published="yakında", created="2026-12-26T10:00:00Z")
    article(db, 7, title="Yarım yazı", body="Nikel ihracatı", cut=True, published="2026-12-26T09:00:00Z")
    return db


@pytest.fixture
def archive(posts):
    return find.open_archive()


def ids(found):
    return [r["id"] for r in found.results]


@pytest.mark.parametrize("word", ["altın", "ALTIN", "altin", "Altın"])
def test_turkish_letters_and_capitals_are_one_word(archive, word):
    assert set(ids(archive.find([word]))) == {3, 4}


def test_an_ending_needs_the_star_and_a_changed_stem_its_second_form(archive):
    assert ids(archive.find(["stok"])) == []
    assert ids(archive.find(["stok*"])) == [5]
    assert set(ids(archive.find(["stok* OR stoğ*"]))) == {2, 5}
    assert ids(archive.find(["çelik*"])) == [] and ids(archive.find(["çeliğ*"])) == [5]


def test_the_title_weighs_more_and_the_order_is_the_same_every_time(archive):
    found = archive.find(["bakır*"])
    assert set(ids(found)) == {1, 2, 6} and ids(found)[-1] == 2          # 2 has the word only in its text
    assert [r["rank"] for r in found.results] == [1, 2, 3]
    scores = [r["score"] for r in found.results]
    assert scores == sorted(scores, reverse=True) and archive.find(["bakır*"]) == found


def test_equally_good_posts_come_newest_first(db):
    for n, day in enumerate(("2026-12-01", "2026-12-03", "2026-12-02"), 1):
        article(db, n, title="Aynı başlık", body="aynı metin", published=f"{day}T09:00:00Z")
    assert ids(find.open_archive().find(["aynı"])) == [2, 3, 1]


def test_several_searches_give_one_list_without_repeats(archive):
    found = archive.find(["bakır* AND maden*", "bakır* AND arz*", "kömür*"])
    assert sorted(ids(found)) == [1, 5] and found.total == 2
    assert ids(archive.find(["bakır* NOT maden*", "nikel"])) and 1 not in ids(archive.find(["bakır* NOT maden*", "nikel"]))


def test_the_period_uses_the_istanbul_day_and_both_ends_count(archive):
    assert ids(archive.find(["ons"], since="2026-12-01", until="2026-12-01")) == [3]         # 21:30 UTC is the next day in Istanbul
    assert ids(archive.find(["ons"], until="2026-11-30")) == []
    undated = archive.find(["bakır*"], since="2026-12-26").results[0]
    assert (undated["id"], undated["day"], undated["published_at"]) == (6, "2026-12-26", None)


def test_a_tag_is_found_by_its_name_or_by_what_eye_mapped_it_to(archive):
    assert set(ids(archive.find(["bakır*"], tag="bakır"))) == set(ids(archive.find(["bakır*"], tag="Copper"))) == {1, 2}
    assert ids(archive.find(["kömür*"], tag="tin")) == []                 # the mapping still waits for me
    assert ids(archive.find(["kömür*"], tag="Bekleyen")) == [5]


def test_a_company_is_found_by_name_or_ticker_and_a_ticker_is_not_a_commodity(archive):
    assert ids(archive.find(["altın"], company="örnek madencilik")) == ids(archive.find(["altın"], company="gold")) == [4]
    assert ids(archive.find(["altın"], tag="gold")) == [3]
    assert ids(archive.find(["altın"], company="Uydurma Çelik")) == [3]   # not classified yet: its name still works


def test_a_limit_shortens_the_list_but_not_the_total(archive):
    found = archive.find(["bakır*"], limit=1)
    assert (len(found.results), found.total, found.to_dict()["cut"]) == (1, 3, True)
    assert archive.find(["bakır*"]).to_dict()["cut"] is False


def test_the_passage_is_the_posts_own_writing(archive):
    by_id = {r["id"]: r for r in archive.find(["bakır*"]).results}
    assert "BAKIR stoğu yeniden azaldı." in by_id[2]["passage"]
    assert by_id[2]["passage"].startswith("…") and by_id[2]["passage"].endswith("…")
    assert by_id[1]["passage"] == "Örnek ülkede bakır madeni üretimi durdurdu."
    assert by_id[6]["passage"] is None                                    # only its title matched


def test_a_post_read_in_part_is_found_and_marked(archive):
    (post,) = archive.find(["nikel"]).results
    assert post["text_status"] == "cut" and post["sentence"] is None
    assert "only a part of the post was readable" in "\n".join(find.lines(archive.find(["nikel"])))


def test_an_answer_says_what_it_cannot_know(archive):
    notes = archive.find(["bakır*"], since="2026-01-01", tag="Bakr", company="Yok").notes
    assert len(notes) == 3 and "'Bakr'" in notes[0] and "'Yok'" in notes[1] and "2026-12-01" in notes[2]
    assert archive.find(["bakır*"], since="2026-12-05", tag="Bakır").notes == []


def test_an_empty_archive_answers(db):
    found = find.open_archive().find(["bakır"], since="2026-01-01")
    assert (found.total, found.archive) == (0, {"posts": 0, "from": None, "to": None}) and find.lines(found)


@pytest.mark.parametrize("searches", [["Çin'in"], ["bakır* AND"], ["(bakır"], ["bakır", ""], ["*"], ["yok:bakır"], ["bakır) OR (altın"], []])
def test_a_search_that_cannot_be_read_is_an_error_not_an_empty_answer(archive, searches):
    with pytest.raises(find.BadSearch):
        archive.find(searches)
    assert ids(archive.find(['"Çin\'in"'])) == [5]


@pytest.mark.parametrize("wrong", [{"since": "1 Aralık"}, {"until": "2026-13-01"}, {"since": "2026-12-02", "until": "2026-12-01"}, {"limit": 0}])
def test_a_wrong_day_or_limit_is_an_error(archive, wrong):
    with pytest.raises(find.BadSearch):
        archive.find(["bakır"], **wrong)


def test_one_archive_answers_many_searches_without_building_its_index_again(posts, monkeypatch):
    built = []
    real = find._post
    monkeypatch.setattr(find, "_post", lambda *a: built.append(1) or real(*a))
    archive = find.open_archive()
    assert len(built) == 7
    article(posts, 8, title="Bakır sonradan geldi")
    posts.execute("DROP TABLE articles")                                  # not needed any more: no search goes back to the database
    assert [archive.find([w]).total for w in ("bakır*", "altın", "bakır*")] == [3, 2, 3]
    assert len(built) == 7


def test_the_connection_reads_posts_and_tags_and_nothing_else(posts):
    from shared import db as dbmod

    conn = dbmod.connect_readonly()
    conn.set_authorizer(find._authorizer)
    for sql in ("SELECT quantity FROM holdings", "SELECT in_portfolio FROM stocks", "SELECT * FROM articles", "DELETE FROM articles"):
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(sql).fetchall()
    conn.close()


def test_the_command_for_reading_and_for_a_program(posts, capsys):
    before = list(posts.iterdump())
    assert cli.main(["find", "bakır* AND arz*", "stoğ*", "--from", "2026-12-01", "--tag", "Bakır"]) == 0
    text = capsys.readouterr().out
    assert "Matches: 2." in text and "Bakır arzı daralıyor" in text and "Passage: " in text and "Archive: 7 posts" in text
    assert cli.main(["find", "bakır*", "--limit", "1", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert (data["total"], data["returned"], data["cut"], data["searches"]) == (3, 1, True, ["bakır*"])
    assert set(data["results"][0]) == {"rank", "id", "day", "published_at", "title", "source", "url", "sentence", "tags", "companies",
                                       "text_status", "passage", "score"}
    assert list(posts.iterdump()) == before                               # no row anywhere: no run, no AI call, no index


def test_the_command_shows_20_unless_told_otherwise(db, capsys):
    for n in range(1, 26):
        article(db, n, title="Bakır notu")
    cli.main(["find", "bakır"])
    text = capsys.readouterr().out
    assert "Matches: 25, the best 20 shown" in text and "\n20. " in text and "\n21. " not in text
    cli.main(["find", "bakır", "--all"])
    assert "\n25. " in capsys.readouterr().out


def test_a_wrong_command_is_said_in_the_form_that_was_asked(posts, capsys):
    assert cli.main(["find", "Çin'in", "--json"]) == 2
    assert "double quotes" in json.loads(capsys.readouterr().out)["error"]
    assert cli.main(["find", "Çin'in"]) == 2 and "Not searched" in capsys.readouterr().out
    for argv in (["find"], ["find", "--tag", "Bakır"], ["find", "a", "--limit", "x"], ["find", "a", "--limit", "3", "--all"], ["find", "a", "--from"]):
        assert cli.main(argv) == 2 and "usage" in capsys.readouterr().out
