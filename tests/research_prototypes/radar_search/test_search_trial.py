"""The trial of the word search, on made-up posts and made-up marks. No model, no real post."""

import json
from fractions import Fraction

import pytest

from research_prototypes.radar_search import trial
from shared import config
from shared import db as dbmod
from tests.radar.helpers import article, tag

ASKED = [{"id": "copper", "group": "practice", "days": 30, "question": "Bakır stokları nasıl değişti?",
          "searches": ["title : bakır* AND stok*"], "forms": {"stok*": "stoğ*"}, "wide": [{"search": "bakır*"}, {"tag": "copper"}]},
         {"id": "firm", "group": "practice", "days": 30, "question": "Uydurma Çelik hakkında ne yazıldı?",
          "searches": ["uydurma*"], "forms": {}, "wide": [{"company": "UCEL"}]}]


@pytest.fixture
def copy(db, tmp_path, monkeypatch):
    """A copy of an archive: 1–3 copper stocks (2 with the changed stem), 4 copper in other words, 5 the firm by its ticker only,
    6 too old, 7–36 about something else."""
    tag(db, "Bakır", "commodity", "copper")
    tag(db, "Uydurma Çelik", "company", "UCEL", 1)
    day = "2026-12-20T09:00:00Z"
    article(db, 1, title="Bakır stokları arttı", body="Depolar doldu.", published=day)
    article(db, 2, title="Bakır stoğu eridi", body="Depolar boşaldı.", published=day)
    article(db, 3, title="Bakır notu", body="Kısa not: stoklar aynı.", published=day)
    article(db, 4, title="Depolarda kırmızı metal azaldı", body="Tonaj geriledi.", tags=("Bakır",), published=day)
    article(db, 5, title="Çelikçiden haber", body="Şirket yeni fırın açtı.", companies=("Uydurma Çelik",), published=day)
    article(db, 6, title="Bakır stokları", body="Eski yazı.", published="2026-10-01T09:00:00Z")
    for n in range(7, 37):
        article(db, n, title=f"Başka konu {n}", body="Hava güzel.", published=day)
    path = tmp_path / "copy.sqlite"
    dbmod.copy_to(db, path)
    questions = tmp_path / "questions.json"
    questions.write_text(json.dumps(ASKED), encoding="utf-8")
    monkeypatch.setattr(trial, "QUESTIONS", questions)
    return path


@pytest.fixture
def go(copy, tmp_path, capsys):
    folder = tmp_path / "trial"

    def _go(command, *more):
        argv = [command, str(folder)] + (["--group", "practice", "--db", str(copy), *more] if command == "prepare" else [])
        return trial.main(argv), capsys.readouterr().out
    _go.folder = folder
    return _go


def mark(folder, related, unsure=()):
    for path in (folder / "marks").iterdir():
        data = json.loads(path.read_text())
        data["reader"] = "test reader"
        for n, m in data["marks"].items():
            m.update(related=int(n) in related[path.stem], why="because", unsure=path.stem == "copper" and int(n) in unsure)
        path.write_text(json.dumps(data))


def results(folder):
    return json.loads((folder / "results.json").read_text())["results"]


def test_the_real_questions_are_twelve_readable_and_the_measuring_ones_fixed(db):
    from shared.radar import find

    practice, measuring = trial.questions_of("practice"), trial.questions_of("measure")
    assert (len(practice), len(measuring)) == (4, 8)
    assert len({q["id"] for q in practice + measuring}) == 12
    archive = find.open_archive()
    for q in practice + measuring:
        assert 3 <= len(q["searches"]) <= 6 and q["wide"] and 14 <= q["days"] <= 60
        archive.find(trial.with_second_forms(q))                          # every search can be read
        for way in q["wide"]:
            trial._wide(archive, way, "2026-01-01", "2026-12-31")
        assert all(any(stem in s for s in q["searches"]) for stem in q["forms"])


def test_a_changed_measuring_question_is_refused(tmp_path, monkeypatch):
    every = json.loads(trial.QUESTIONS.read_text(encoding="utf-8"))
    changed = tmp_path / "q.json"
    monkeypatch.setattr(trial, "QUESTIONS", changed)
    every[0]["searches"].append("yeni")                                   # practice may change
    changed.write_text(json.dumps(every), encoding="utf-8")
    assert len(trial.questions_of("measure")) == 8
    every[-1]["searches"].append("yeni")
    changed.write_text(json.dumps(every), encoding="utf-8")
    with pytest.raises(trial.TrialError, match="after they were fixed"):
        trial.questions_of("measure")


def test_prepare_collects_in_several_ways_and_does_not_tell_the_reader(go):
    code, said = go("prepare")
    assert code == 0 and "3 found by the search" in said
    copper = results(go.folder)["copper"]
    assert set(copper["ways"]["plain"]) == {1, 2, 3} and set(copper["ways"]["stem"]) == {1, 3}
    assert copper["wide"] == [1, 2, 3, 4] and copper["posts_in_period"] == 35            # 6 is older than the period
    assert len(copper["random"]) == 20 and copper["rest"] == 31 and not set(copper["random"]) & {1, 2, 3, 4, 6}
    assert set(copper["to_read"]) == {1, 2, 3, 4, *copper["random"]} and copper["to_read"] != sorted(copper["to_read"])
    text = (go.folder / "to_read" / "copper_1.md").read_text()
    assert "Bakır stoğu eridi" in text and "Depolar boşaldı." in text
    assert not any(word in text for word in ("plain", "random", "rank", "score", "Copper output"))
    assert results(go.folder)["firm"]["ways"]["plain"] == results(go.folder)["firm"]["ways"]["stem"] == []
    assert 5 in results(go.folder)["firm"]["wide"] and results(go.folder)["firm"]["ways"]["tags"] == results(go.folder)["firm"]["ways"]["sentence"] == [5]


def test_prepare_reads_a_copy_only_and_writes_outside_the_repository(go, copy, tmp_path, capsys):
    before = copy.read_bytes()
    assert go("prepare")[0] == 0 and copy.read_bytes() == before
    assert go("prepare")[0] == 1                                          # the folder is used
    for folder, path, why in ((tmp_path / "b", config.db_path(), "own database"), (config.ROOT / "x", copy, "outside the repository"),
                              (tmp_path / "b", tmp_path / "none", "no database")):
        assert trial.main(["prepare", str(folder), "--group", "practice", "--db", str(path)]) == 1
        assert why in capsys.readouterr().out and not folder.exists()


def test_too_many_posts_stop_it_and_nothing_is_dropped(go, monkeypatch):
    monkeypatch.setattr(trial, "MOST_TO_READ", 22)
    code, said = go("prepare")
    assert code == 1 and "nothing was written" in said and "copper" in said and not go.folder.exists()
    assert go("prepare", "--accept", "nothing")[0] == 1
    assert go("prepare", "--accept", "copper")[0] == 0 and len(results(go.folder)["copper"]["to_read"]) == 24


def test_an_unfinished_reading_gives_no_rate(go):
    go("prepare")
    assert "missing for 24 post(s)" in go("report")[1]
    mark(go.folder, {"copper": {1}, "firm": {5}})
    path = go.folder / "marks" / "copper.json"
    data = json.loads(path.read_text())
    path.write_text(json.dumps({**data, "reader": " "}))
    assert go("report")[0] == 1
    data["marks"].popitem()
    path.write_text(json.dumps(data))
    assert "exactly the posts" in go("check")[1]


def test_the_report_from_marks_to_rates(go):
    go("prepare")
    mark(go.folder, {"copper": {1, 2, 4}, "firm": {5}})
    code, said = go("report")
    assert code == 0 and said == (go.folder / "report.txt").read_text()
    assert "found (estimate) 66.7% (2/3) · useful 66.7% (2/3) · first ten 20.0% (2/10) (no target" in said
    assert "none of 20 random posts was related, out of 31" in said and "up to 13.9%" in said
    assert "practice: no verdict" in said and "reached" not in said.split("All questions")[1]
    assert "Second forms of changed stems brought 1 related and 0 other post(s)." in said
    assert "PROVISIONAL" in said and "ESTIMATE" in said
    missed = json.loads((go.folder / "missed.json").read_text())
    assert [(m["question"], m["id"], m["reason"]) for m in missed] == [("copper", 4, None), ("firm", 5, None)]
    missed[0]["reason"] = "other_words"
    (go.folder / "missed.json").write_text(json.dumps(missed))
    assert "other_words 1" in go("report")[1] and json.loads((go.folder / "missed.json").read_text()) == missed
    missed[0]["reason"] = "bad luck"
    (go.folder / "missed.json").write_text(json.dumps(missed))
    assert go("report")[0] == 1


def test_a_related_random_post_lowers_the_estimate(go):
    go("prepare")
    by_chance = results(go.folder)["copper"]["random"][0]
    mark(go.folder, {"copper": {1, 2, 3, by_chance}, "firm": set()})
    said = go("report")[1]
    assert "found (estimate) 75.0% (3/4)" in said
    assert "projected on all of them, about 65.9% was found" in said       # 3 / (3 + 31 × 1/20)
    assert "Random posts were related too in: copper." in said
    assert "No related post is known: in no average" in said


def test_the_owner_judges_one_random_post_blind_and_every_unsure_one_and_has_the_last_word(go):
    go("prepare")
    mark(go.folder, {"copper": {1, 2, 3}, "firm": {5}}, unsure={3})
    assert go("check")[0] == 0
    form = json.loads((go.folder / "owner.json").read_text())
    assert [len(form[q]["random"]) for q in ("copper", "firm")] == [1, 1] and form["copper"]["unsure"] == {"3": None}
    text = (go.folder / "owner.md").read_text()
    assert text.count("Drawn at random") == 2 and text.count("The reader was unsure:** related, because: because") == 1
    assert "PROVISIONAL: 3 answer(s)" in go("report")[1]
    form["copper"]["unsure"]["3"] = False
    (drawn,) = form["copper"]["random"]
    form["copper"]["random"][drawn] = int(drawn) in {1, 2}
    (other,) = form["firm"]["random"]
    form["firm"]["random"][other] = int(other) != 5                       # disagrees
    (go.folder / "owner.json").write_text(json.dumps(form))
    said = go("report")[1]
    assert "PROVISIONAL" not in said and "1 of 2 random marks agreed" in said and "useful 66.7% (2/3)" in said
    assert go("check")[0] == 1                                            # the owner's answers are not overwritten


def found_with(plain, rest=0, random=()):
    return {"ways": {w: plain for w in trial.WAYS}, "random": list(random), "rest": rest, "wide": []}


@pytest.mark.parametrize("related, plain, found, useful, first_ten", [
    (range(1, 11), list(range(1, 13)), (10, 10), (10, 12), (10, 10)),
    (range(1, 11), [20, 21, *range(1, 9)], (8, 10), (8, 10), (8, 10)),
    ([1], [], (0, 1), None, (0, 10)),
    ([], [1, 2], None, None, None)])
def test_the_rates_of_one_question(related, plain, found, useful, first_ten):
    final = {n: n in related for n in range(1, 30)}
    assert trial.measure(found_with(plain), final)["ways"]["plain"] == {"found": found, "useful": useful, "first_ten": first_ten}


def test_each_question_with_ten_related_posts_must_reach_the_first_ten(go, monkeypatch):
    go("prepare")
    about = json.loads((go.folder / "results.json").read_text())
    about["group"] = "measure"
    everything = {q: set(f["to_read"]) for q, f in about["results"].items()}
    for f in about["results"].values():
        f["ways"] = {w: list(f["to_read"]) for w in trial.WAYS}
        f["random"], f["rest"] = [], 0
    (go.folder / "results.json").write_text(json.dumps(about))
    mark(go.folder, everything)
    assert "first ten (the weakest question counts): 100.0%, target 80.0%: reached" in go("report")[1]
    weak = about["results"]["firm"]["to_read"]
    mark(go.folder, {**everything, "firm": set(weak[3:])})                # 7 of the first ten, the other question has 10
    said = go("report")[1]
    assert "counts): 70.0%, target 80.0%: NOT reached" in said and "useful (average)" in said and "every post of the period was read" in said


@pytest.fixture
def measuring(db, tmp_path, monkeypatch, capsys):
    """A whole measuring trial, from the archive to the report. `found` posts on copper stocks that the search returns, ten on the firm, and
    `others`. The reader marks everything the search returned as related, and `hits` of the random posts of the copper question."""
    def _run(found, others, hits, owner_rejects_hit=False):
        rows = ([(f"Bakır stokları {n}", "Depolar doldu.") for n in range(found)] + [(f"Uydurma Çelik {n}", "Fırın açıldı.") for n in range(10)]
                + [(f"Başka konu {n}", "Kırmızı metalin depolardaki tonajı geriledi.") for n in range(others)])
        db.executemany("INSERT INTO articles (url, site, title, full_text, published_at, created_at) VALUES (?, 's', ?, ?, ?, 'x')",
                       [(f"https://www.emtiadefteri.com/{n}/", title, text, "2026-12-20T09:00:00Z") for n, (title, text) in enumerate(rows)])
        db.commit()
        dbmod.copy_to(db, tmp_path / "copy.sqlite")
        asked = [{**q, "group": "measure"} for q in ASKED]
        (tmp_path / "q.json").write_text(json.dumps(asked), encoding="utf-8")
        monkeypatch.setattr(trial, "QUESTIONS", tmp_path / "q.json")
        monkeypatch.setattr(trial, "FIXED", trial.digest(asked))
        folder = tmp_path / "trial"
        assert trial.main(["prepare", str(folder), "--group", "measure", "--db", str(tmp_path / "copy.sqlite")]) == 0
        got = results(folder)
        by_chance = got["copper"]["random"][:hits]
        mark(folder, {"copper": {*got["copper"]["ways"]["plain"], *by_chance}, "firm": set(got["firm"]["ways"]["plain"])}, unsure=by_chance)
        if owner_rejects_hit:
            trial.main(["check", str(folder)])
            form = json.loads((folder / "owner.json").read_text())
            form["copper"]["unsure"] = {str(n): False for n in by_chance}
            (folder / "owner.json").write_text(json.dumps(form))
        capsys.readouterr()
        assert trial.main(["report", str(folder)]) == 0
        copper, _, rest = capsys.readouterr().out.partition("firm: ")
        firm, _, overall = rest.partition("All questions")
        return copper, firm, overall
    return _run


def test_a_high_rate_is_inconclusive_when_a_random_post_was_related(measuring):
    """The owner's example: 20 of 21 known posts, one hit among 20 of 1,000 unread. The other question is perfect and must not hide it."""
    copper, firm, overall = measuring(found=20, others=990, hits=1)
    assert "found (estimate) 95.2% (20/21)" in copper and "out of 1000" in copper and "about 28.6% was found" in copper
    assert "found: INCONCLUSIVE" in copper
    assert "found (estimate) 100.0% (10/10)" in firm and "found: reached" in firm
    assert "found (estimate, average): 97.6%, target 90.0%: INCONCLUSIVE" in overall and "related too in: copper." in overall
    assert "useful (average): 100.0%, target 50.0%: reached" in overall                 # only the coverage is uncertain


def test_a_hit_the_owner_rejects_leaves_nothing_open(measuring):
    copper, _, overall = measuring(found=20, others=990, hits=1, owner_rejects_hit=True)
    assert "100.0% (20/20)" in copper and "found: reached" in copper and "average): 100.0%, target 90.0%: reached" in overall


def test_a_rate_is_certain_when_every_post_was_read(measuring):
    """Ten posts besides the firm's: all 20 unread ones are in the sample, so its hit is a known miss and nothing more can hide."""
    copper, _, overall = measuring(found=19, others=10, hits=1)
    assert "95.0% (19/20)" in copper and "every post of the period was read" in copper and "found: reached" in copper
    assert "average): 97.5%, target 90.0%: reached" in overall and "INCONCLUSIVE" not in copper + overall and "probably lower" not in overall


def test_a_missed_target_stays_missed_although_posts_are_unread(measuring):
    copper, _, overall = measuring(found=6, others=990, hits=2)
    assert "75.0% (6/8)" in copper and "found: NOT reached" in copper
    assert "average): 87.5%, target 90.0%: NOT reached" in overall


def test_what_a_sample_without_a_hit_leaves_open():
    assert trial.not_excluded(20, 4000) == pytest.approx(0.139, abs=0.001)
    assert trial.not_excluded(5, 5) is None and trial.not_excluded(0, 0) is None
    assert trial._mean([None, Fraction(1, 2), Fraction(1)]) == Fraction(3, 4) and trial._mean([None]) is None


def test_usage(capsys):
    for argv in ([], ["prepare", "x"], ["prepare", "x", "--group", "all", "--db", "y"], ["report"]):
        assert trial.main(argv) == 2 and "usage" in capsys.readouterr().out
