"""The offline replay on made-up posts. The record is written by Agent 5 itself (scripted model) and the marks by the search trial's own tool, so
the formats are the real ones. No real post, no model, no network."""

import dataclasses
import hashlib
import json
import os
import sqlite3

import pytest

from agents.interpretation import ask
from research_prototypes.agent5_replay import command, inputs, replay
from research_prototypes.radar_search import trial
from shared import config
from shared import db as dbmod
from shared.radar import find
from tests.interpretation.test_interpretation import Model, claim, plan, read
from tests.radar.helpers import article

LIMIT = 8
QUESTION = "Çin'de kömür üretimi neden kesiliyor?"
SECRETS = ("GİZLİBAŞLIK", "GİZLİMETİN", "gizliadres", "kömür", "göçük", "ocak", "Çin", "emtia", "reader-name", "gizlineden")
QUOTE = "GİZLİMETİN kömür ocağı kaza sonrası kapatıldı."


@pytest.fixture
def small(monkeypatch):
    """Agent 5's limits, small enough for a handful of posts."""
    real = config.settings
    monkeypatch.setattr(config, "settings", lambda: {**real(), "interpretation": {"max_sifted": LIMIT, "max_read": 2, "max_chars": 8000}})


@pytest.fixture
def world(db, small, tmp_path, monkeypatch):
    """1–12 coal and a mine, 13–16 coal alone, 17–20 a cave-in without the word coal (second round only), 21–40 something else."""
    def post(n, title, body):
        article(db, n, title=f"GİZLİBAŞLIK {title} {n}", body=body, published=f"2026-12-{1 + n % 20:02d}T09:00:00Z",
                url=f"https://www.emtiadefteri.com/gizliadres-{n}/")
    for n in range(1, 13):
        post(n, "kömür", f"{QUOTE} {'maden ' * (n % 4 + 1)}")
    for n in range(13, 17):
        post(n, "kömür", "GİZLİMETİN fiyat sakin." + " Eski göçük unutuldu." * (n == 13))          # 13: both rounds
    for n in range(17, 21):
        post(n, "galeri", "GİZLİMETİN göçük sonrası boşaltıldı.")
    for n in range(21, 41):
        post(n, "hava", "GİZLİMETİN güneşli.")
    files = tmp_path / "trials"
    files.mkdir()
    copy = files / "copy.sqlite"
    dbmod.copy_to(db, copy)

    questions = tmp_path / "questions.json"
    questions.write_text(json.dumps([
        {"id": "china_coal", "group": "practice", "days": 60, "question": QUESTION, "searches": ["kömür* AND maden*"], "forms": {},
         "wide": [{"search": "kömür*"}, {"search": "göçük*"}]},
        {"id": "other", "group": "practice", "days": 60, "question": "Hava nasıl?", "searches": ["hava* AND 21"], "forms": {}, "wide": [{"search": "hava* AND 22"}]}]),
        encoding="utf-8")
    monkeypatch.setattr(trial, "QUESTIONS", questions)
    practice = files / "practice"
    trial.prepare(practice, "practice", copy, [])
    mark(practice, related=set(range(1, 13)) | {17, 18}, unsure={12, 13, 14})
    trial.check(practice)
    about = json.loads((practice / "results.json").read_text())["results"]["china_coal"]

    made = World(files, copy, files / "record.json", practice, (about["from"], about["to"]), monkeypatch)
    made.ask()
    return made


def on(posts, *numbers, quote=QUOTE):
    """One claim for each of these places among the posts Agent 5 read that hold the quote."""
    holding = [x["n"] for x in posts if QUOTE in x["text"]]
    return [claim(i, holding[place], quote, "Kömür ocağı kaza sonrası kapatıldı.") for i, place in enumerate(numbers, 1)]


@dataclasses.dataclass
class World:
    files: object
    copy: object
    record: object
    practice: object
    period: tuple
    monkeypatch: object
    made: ask.Result = None
    runs: int = 0

    def ask(self, limits=None, **answers):
        """Agent 5 itself answers, with a scripted model, and its record is written as its own command writes it."""
        if limits:
            real = config.settings
            self.monkeypatch.setattr(config, "settings", lambda: {**real(), "interpretation": {**real()["interpretation"], **limits}})
        model = Model(**{"plan": plan([["kömür*"], ["maden*"]], [["kömür*"]]), "more": {"searches": [{"groups": [["göçük*"]]}]},
                         "sift": lambda p: {"posts": [{"n": x["n"], "related": "no" if x["n"] in (2, 3) else "yes"} for x in p["posts"]]},
                         "pick": lambda p: {"read": sorted(x["n"] for x in p["posts"])}, "read": lambda p: read(on(p["posts"], 0)), **answers})
        self.made = ask.answer(QUESTION, find.open_archive(), model, config.settings()["interpretation"], since=self.period[0], until=self.period[1])
        self.record.write_text(json.dumps(dataclasses.asdict(self.made), ensure_ascii=False, indent=1), encoding="utf-8")
        return [c["name"] for c in self.made.calls]

    def go(self, capsys, **changed):
        """(exit code, report or None, everything printed and written)"""
        self.runs += 1
        out = self.files / f"out{self.runs}"
        given = {"--db": self.copy, "--record": self.record, "--practice-dir": self.practice, "--out": out,
                 **{"--" + k.replace("_", "-"): v for k, v in changed.items()}}
        code = command.main([str(x) for pair in given.items() for x in pair])
        said = capsys.readouterr()
        file = out / "report.json"
        written = "".join(p.read_text() for p in sorted(out.iterdir())) if out.is_dir() else ""
        return code, json.loads(file.read_text()) if file.exists() else None, said.out + said.err + written

    def change(self, path, edit):
        data = json.loads(path.read_text())
        edit(data)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def mark(folder, related, unsure):
    for path in (folder / "marks").iterdir():
        data = json.loads(path.read_text())
        data["reader"] = "reader-name"
        for n, m in data["marks"].items():
            m.update(related=path.stem == "china_coal" and int(n) in related, why="gizlineden", unsure=path.stem == "china_coal" and int(n) in unsure)
        path.write_text(json.dumps(data))


def swap(data: dict, a, b) -> dict:
    """The same names and values with two of them in each other's place."""
    keys = list(data)
    i, j = keys.index(a), keys.index(b)
    keys[i], keys[j] = keys[j], keys[i]
    return {k: data[k] for k in keys}


# --- the same run again

def test_agent_5s_own_record_is_reproduced(world, capsys):
    code, done, _ = world.go(capsys)
    assert (code, done["verdict"], done["replay"]["result"]) == (0, "PASS", "PASS")
    assert (done["replay"]["searches"], done["replay"]["candidates"], done["replay"]["first"]) == (3, 20, LIMIT)
    assert [s["posts"] for s in done["analysis"]["searches"]] == [s["found"] for s in world.made.searches] == [12, 16, 5]


def test_the_two_orders_are_rebuilt_from_the_searches_alone():
    lists = [[1, 2, 3], [4, 1, 5, 6], [7]]
    assert replay.in_order_met(lists) == {1: [1, 2], 2: [1], 3: [1], 4: [2], 5: [2], 6: [2], 7: [3]}
    assert list(replay.in_order_met(lists)) == [1, 2, 3, 4, 5, 6, 7]
    assert replay.in_turn(lists, 100) == [1, 4, 7, 2, 3, 5, 6] and replay.in_turn(lists, 4) == [1, 4, 7, 2]
    assert replay.in_turn([], 5) == replay.in_turn([[], []], 5) == []


def test_the_records_two_orders_differ_and_are_checked_apart(world, capsys):
    data = json.loads(world.record.read_text())
    assert list(data["trail"])[:LIMIT] != list(data["sifted"])
    first, second = list(data["sifted"])[:2]
    world.change(world.record, lambda d: d.update(sifted=swap(d["sifted"], first, second)))
    code, done, _ = world.go(capsys)
    assert code == 1 and done["analysis"] is None
    assert done["replay"]["first_difference"] == {"check": "sifted_order", "position": 1, "recorded": int(second), "replayed": int(first),
                                                  "recorded_length": LIMIT, "replayed_length": LIMIT}


def test_a_trail_in_another_order_fails(world, capsys):
    third, fourth = list(world.made.trail)[2:4]
    world.change(world.record, lambda d: d.update(trail=swap(d["trail"], str(third), str(fourth))))
    code, done, _ = world.go(capsys)
    assert code == 1 and done["replay"]["first_difference"]["check"] == "trail_order" and done["replay"]["first_difference"]["position"] == 3


def test_the_right_number_of_posts_with_a_wrong_one_among_them_fails(world, capsys):
    """Every count agrees: only the members tell."""
    wrong, right = "30", str(list(world.made.trail)[4])
    world.change(world.record, lambda d: d.update(trail={wrong if k == right else k: v for k, v in d["trail"].items()}))
    code, done, said = world.go(capsys)
    first = done["replay"]["first_difference"]
    assert code == 1 and (first["check"], first["search"], first["recorded"], first["replayed"]) == ("search_members", 1, 30, int(right))
    assert (first["only_recorded"], first["only_replayed"]) == (1, 1) and done["analysis"] is None and "Nothing was analysed" in said


@pytest.mark.parametrize("edit, check", [
    (lambda d: d["searches"][1].update(found=99), "search_count"),
    (lambda d: d["trail"].popitem(), "search_members"), (lambda d: d.update(trail={}), "search_members"),
    (lambda d: d["sifted"].popitem(), "sifted_order"),
    (lambda d: d.update(matched=7), "matched"),
    (lambda d: d["archive"].update(posts=39), "archive"),
    (lambda d: next(iter(d["trail"].values())).update(day="2026-12-31"), "day_of_post")])
def test_every_other_difference_fails_too(world, capsys, edit, check):
    world.change(world.record, edit)
    code, done, _ = world.go(capsys)
    assert (code, done["verdict"], done["replay"]["first_difference"]["check"], done["analysis"]) == (1, "FAIL", check, None)


def test_another_copy_fails(world, db, capsys):
    article(db, 41, title="kömür maden", body="yeni", published="2026-12-10T09:00:00Z")
    other = dbmod.copy_to(db, world.files / "other.sqlite")
    code, done, _ = world.go(capsys, db=other)
    assert code == 1 and done["replay"]["first_difference"] == {"check": "archive", "field": "posts", "recorded": 40, "replayed": 41}


def test_the_marks_are_not_even_read_after_a_difference(world, capsys, monkeypatch):
    world.change(world.record, lambda d: d.update(matched=7))
    monkeypatch.setattr(inputs, "marks", lambda folder: pytest.fail("the marks were read"))
    assert world.go(capsys)[0] == 1


# --- the analysis

def test_what_became_of_every_related_post(world, capsys):
    a = world.go(capsys)[1]["analysis"]
    made, ways = world.made, {w["id"]: w for w in a["related_posts"]}
    assert set(ways) == set(range(1, 13)) | {17, 18} and a["marks"]["related"] == 14
    for n, way in ways.items():
        assert way["stage"] == made.trail[n]["stage"] and way["found_by"] == len(made.trail[n]["searches"])
        assert [r["search"] for r in way["ranks"]] == made.trail[n]["searches"]
        assert way["place_first"] == (list(made.sifted).index(n) + 1 if n in made.sifted else None)
        assert way["place_met"] == list(made.trail).index(n) + 1
    archive = trial.open_copy(world.copy)
    for k, s in enumerate(made.searches, 1):                                # the ranks are those of `find`
        order = [r["id"] for r in archive.find([s["search"]], since=made.since, until=made.until).results]
        assert all(r["rank"] == order.index(n) + 1 and r["of"] == len(order) for n, w in ways.items() for r in w["ranks"] if r["search"] == k)
    outside = a["related_outside_first"]
    assert outside and set(outside) == {n for n in ways if n not in made.sifted}
    assert sum(a["related_by_stage"].values()) == 14 and a["related_by_stage"]["over_the_limit"] == len(outside)


def test_a_post_found_by_several_searches_is_one_candidate(world, capsys):
    a = world.go(capsys)[1]["analysis"]
    assert sum(s["posts"] for s in a["searches"]) == 33 and a["candidates"]["posts"] == 20
    assert all(w["found_by"] == 2 and not w["second_round_only"] for w in a["related_posts"] if w["id"] <= 12)


def test_what_only_the_second_round_brought(world, capsys):
    second = world.go(capsys)[1]["analysis"]["second_round_only"]
    assert set(second["ids"]) == {17, 18, 19, 20} and second["related_ids"] == [17, 18]
    assert {k: second[k] for k in ("posts", "related", "unrelated", "unknown")} == {"posts": 4, "related": 2, "unrelated": 2, "unknown": 0}
    assert world.made.trail[13]["searches"] == [2, 3]                       # found in both rounds: not the second round's alone
    assert second["in_first"]["posts"] == len({17, 18, 19, 20} & set(world.made.sifted))


def test_found_and_missed_by_the_old_search_are_kept_apart(world, capsys):
    a = world.go(capsys)[1]["analysis"]
    assert (a["found_before"]["posts"], a["missed_before"]["posts"]) == (12, 2)
    for part in ("found_before", "missed_before"):
        assert sum(a[part]["by_stage"].values()) == a[part]["posts"]


def test_a_related_post_no_search_found_is_said(world, capsys):
    lost = str(unseen(world))
    world.change(world.practice / "marks" / "china_coal.json", lambda d: d["marks"][lost].update(related=True))
    a = world.go(capsys)[1]["analysis"]
    (lost,) = [w for w in a["related_posts"] if w["stage"] == "not_found"]
    assert (lost["found_by"], lost["ranks"], lost["place_met"], lost["place_first"]) == (0, [], None, None) and a["related_by_stage"]["not_found"] == 1


def unseen(world) -> int:
    """A marked post (one of the random ones) that Agent 5 never found."""
    marked = json.loads((world.practice / "marks" / "china_coal.json").read_text())["marks"]
    return next(int(n) for n in marked if int(n) not in world.made.trail)


def test_the_owners_word_counts_and_an_open_answer_stays_provisional(world, capsys):
    before = world.go(capsys)[1]["analysis"]["marks"]
    assert before["provisional"] and (before["owner_answers_applied"], before["owner_answers_open"]) == (0, 4)
    world.change(world.practice / "owner.json", lambda d: d["china_coal"].update(unsure={"12": False, "13": True, "14": None}))
    a = world.go(capsys)[1]["analysis"]
    ids = {w["id"] for w in a["related_posts"]}
    assert 12 not in ids and 13 in ids and 14 not in ids
    assert a["marks"] == {"marked": 40, "related": 14, "owner_answers_applied": 2, "owner_changed": 2, "owner_answers_open": 2, "provisional": True}


def test_a_post_without_a_mark_is_unknown(world, capsys):
    def forget(d):
        d["results"]["china_coal"]["to_read"].remove(16)
    world.change(world.practice / "results.json", forget)
    world.change(world.practice / "marks" / "china_coal.json", lambda d: d["marks"].pop("16"))
    (world.practice / "owner.json").unlink()
    trial.check(world.practice)                                             # asks the owner again, as the trial would
    a = world.go(capsys)[1]["analysis"]
    assert a["candidates"] == {"posts": 20, "related": 14, "unrelated": 5, "unknown": 1}


def test_tokens_are_summed_for_each_kind_of_call(world, capsys):
    tokens = world.go(capsys)[1]["analysis"]["tokens"]
    names = [c["name"] for c in world.made.calls]
    assert {n: c["calls"] for n, c in tokens["by_call"].items()} == {n: names.count(n) for n in names}
    assert (tokens["input"], tokens["output"], tokens["all"]) == (1000 * len(names), 100 * len(names), 1100 * len(names))


def test_the_reported_numbers_are_shown_and_decide_nothing(world, capsys):
    done = world.go(capsys)[1]
    assert done["verdict"] == "PASS" and done["history"]["posts"] == {"reported": 5593, "here": 40, "same": False}
    assert {n: h["reported"] for n, h in done["history"].items()} == {
        "posts": 5593, "candidates": 265, "first": 100, "related": 48, "related_in_first": 35, "related_outside_first": 13, "tokens": 44397}


# --- what is missing is never a pass

@pytest.mark.parametrize("name", ["question", "since", "until", "archive", "searches", "matched", "trail", "sifted", "read", "claims", "dropped_claims",
                                  "calls"])
def test_a_record_without_a_part_is_not_measurable(world, capsys, name):
    world.change(world.record, lambda d: d.pop(name))
    code, done, _ = world.go(capsys)
    assert (code, done["verdict"], done["analysis"]) == (3, "NOT MEASURABLE", None) and f"`{name}`" in done["reason"]


@pytest.mark.parametrize("edit", [
    lambda d: d.update(since=None), lambda d: d.update(trail=[]), lambda d: d.update(calls=[]), lambda d: d["calls"][0].update(input=None),
    lambda d: d["calls"][0].update(name="GİZLİMETİN"), lambda d: d["searches"][0].update(round=3), lambda d: d["searches"].reverse(),
    lambda d: d["searches"].append(d["searches"][-1]), lambda d: d["searches"][0].update(search='"açık'),
    lambda d: d["sifted"].update({"x1": "yes"}), lambda d: d["sifted"].update({"01": "yes"}),
    lambda d: next(iter(d["trail"].values())).update(stage="GİZLİMETİN"), lambda d: next(iter(d["trail"].values())).update(searches=[1, 1]),
    lambda d: d["trail"][next(iter(d["sifted"]))].update(stage="over_the_limit")])
def test_a_damaged_record_is_not_measurable_and_repeats_nothing(world, capsys, edit):
    world.change(world.record, edit)
    code, done, said = world.go(capsys)
    assert (code, done["verdict"], done["analysis"]) == (3, "NOT MEASURABLE", None) and "GİZLİ" not in said and "açık" not in said


def test_a_post_id_that_stands_twice_in_a_file_is_seen(world, capsys):
    text, first = world.record.read_text(), next(iter(world.made.sifted))
    world.record.write_text(text.replace('"sifted": {', f'"sifted": {{"{first}": "yes", ', 1))
    code, done, _ = world.go(capsys)
    assert code == 3 and "twice" in done["reason"]


@pytest.mark.parametrize("file, edit", [
    ("results.json", lambda d: d.update(group="measure")), ("results.json", lambda d: d["results"].pop("china_coal")),
    ("results.json", lambda d: d["results"]["china_coal"].update({"from": "2026-11-02"})),
    ("results.json", lambda d: d["results"]["china_coal"].update(question="Başka soru?")),
    ("results.json", lambda d: d["archive"].update(posts=39)), ("results.json", lambda d: d["results"]["china_coal"]["ways"].pop("plain")),
    ("marks/china_coal.json", lambda d: d["marks"].popitem()), ("marks/china_coal.json", lambda d: d["marks"]["1"].update(related=None)),
    ("owner.json", lambda d: d.pop("china_coal")), ("owner.json", lambda d: d["china_coal"]["unsure"].update({"12": "yes"})),
    ("owner.json", lambda d: d["china_coal"]["unsure"].update({"999": True}))])
def test_marks_that_do_not_fit_leave_the_replay_standing_but_are_no_pass(world, capsys, file, edit):
    world.change(world.practice / file, edit)
    code, done, _ = world.go(capsys)
    assert (code, done["verdict"], done["replay"]["result"], done["analysis"]) == (3, "NOT MEASURABLE", "PASS", None)


@pytest.mark.parametrize("file", ["results.json", "marks/china_coal.json", "owner.json"])
def test_a_missing_file_of_the_trial_is_no_pass(world, capsys, file):
    (world.practice / file).unlink()
    code, done, _ = world.go(capsys)
    assert code == 3 and "missing" in done["reason"]


# --- the audit of pull request 107: six damaged inputs that once passed, and what belongs to them

def no_pass(world, capsys, words):
    code, done, said = world.go(capsys)
    assert (code, done["verdict"], done["analysis"]) == (3, "NOT MEASURABLE", None) and words in done["reason"] and "GİZLİ" not in said


def drop_calls(*names):
    return lambda d: d.update(calls=[c for c in d["calls"] if c["name"] not in names])


@pytest.mark.parametrize("edit", [
    drop_calls("more"), drop_calls("sift"), lambda d: d.update(calls=d["calls"][:1]),                        # the three of the audit
    *[drop_calls(name) for name in ("plan", "pick", "read", "check", "interpret")],
    lambda d: d["calls"].reverse(), lambda d: d["calls"].insert(2, d["calls"][2]), lambda d: d["calls"].append(d["calls"][-1]),
    lambda d: d["calls"].insert(4, {"name": "pick", "input": 1, "output": 1})],
    ids=["no more", "no sift", "only plan", "no plan", "no pick", "no read", "no check", "no interpret", "reversed", "sift twice", "interpret twice", "pick twice"])
def test_calls_that_cannot_have_been_this_run_are_no_pass(world, capsys, edit):
    assert [c.name for c in map(lambda c: type("C", (), c), world.made.calls)] == ["plan", "more", "sift", "pick", "read", "check", "interpret"]
    world.change(world.record, edit)
    no_pass(world, capsys, "model calls")


def test_one_sorting_call_missing_among_several_is_seen(world, capsys):
    assert world.ask({"max_sifted": 30}, plan=plan([["gizlimetin*"]])).count("sift") == 2 and world.go(capsys)[0] == 0
    world.change(world.record, lambda d: d["calls"].pop(2))
    no_pass(world, capsys, "model calls")


@pytest.mark.parametrize("edit", [
    lambda d: d["china_coal"].clear(), lambda d: d["china_coal"].pop("unsure"),                             # the two of the audit
    lambda d: d["china_coal"].pop("random"), lambda d: d["china_coal"]["unsure"].pop("13"), lambda d: d["china_coal"]["random"].clear(),
    lambda d: d["china_coal"]["unsure"].update({"1": None}), lambda d: d["china_coal"].update(more={}),
    lambda d: d["china_coal"].update(random=d["china_coal"]["unsure"], unsure=d["china_coal"]["random"])],
    ids=["emptied", "no unsure", "no random", "one unsure gone", "random emptied", "one too many", "another part", "parts swapped"])
def test_an_owner_file_that_does_not_ask_what_the_trial_asked_is_no_pass(world, capsys, edit):
    world.change(world.practice / "owner.json", edit)
    no_pass(world, capsys, "owner.json")


def test_an_open_answer_is_valid_and_provisional_and_a_full_file_is_not(world, capsys):
    code, done, said = world.go(capsys)
    assert code == 0 and done["analysis"]["marks"]["owner_answers_open"] == 4 and "PROVISIONAL: 4" in said
    world.change(world.practice / "owner.json", lambda d: [part.update({n: False for n in part}) for part in d["china_coal"].values()])
    code, done, said = world.go(capsys)
    assert code == 0 and done["analysis"]["marks"]["owner_answers_applied"] == 4 and not done["analysis"]["marks"]["provisional"] and "PROVISIONAL" not in said


def test_without_an_unsure_mark_the_part_is_there_and_empty(world, capsys):
    mark(world.practice, related=set(range(1, 13)) | {17, 18}, unsure=set())
    (world.practice / "owner.json").unlink()
    trial.check(world.practice)
    assert json.loads((world.practice / "owner.json").read_text())["china_coal"]["unsure"] == {}
    assert world.go(capsys)[1]["analysis"]["marks"]["owner_answers_open"] == 1


@pytest.mark.parametrize("file, edit", [("results.json", lambda d: d.pop("seed")), ("marks/china_coal.json", lambda d: d["marks"]["20"].pop("unsure")),
                                        ("marks/china_coal.json", lambda d: d["marks"]["20"].update(unsure=True))])
def test_what_the_owner_was_asked_cannot_be_rebuilt_from_changed_marks(world, capsys, file, edit):
    world.change(world.practice / file, edit)
    assert world.go(capsys)[:2][0] == 3


def stage_of(world, wanted):
    return next(n for n, way in world.made.trail.items() if way["stage"] == wanted)


def set_stage(post, stage):
    return lambda d: d["trail"][str(post)].update(stage=stage)


def test_a_post_that_was_not_read_cannot_have_been_used(world, capsys):
    """The case of the audit: a related post, not in `read`, told as shown."""
    world.ask(pick=lambda p: {"read": [x["n"] for x in p["posts"] if x["n"] > 12]}, read=read([]))          # coal stays unread
    post = next(n for n, way in world.made.trail.items() if way["stage"] == "not_chosen_to_read" and n <= 12)
    assert world.go(capsys)[0] == 0
    world.change(world.record, set_stage(post, "claim_shown"))
    no_pass(world, capsys, f"post {post}")


@pytest.mark.parametrize("was, told", [
    ("claim_shown", "read_without_claim"), ("claim_shown", "claim_removed"), ("claim_shown", "not_chosen_to_read"), ("read_without_claim", "claim_shown"),
    ("read_without_claim", "claim_removed"), ("not_chosen_to_read", "read_without_claim"), ("judged_unrelated", "not_chosen_to_read"),
    ("over_the_limit", "not_chosen_to_read")])
def test_every_stage_follows_from_the_other_parts(world, capsys, was, told):
    world.ask(sift=lambda p: {"posts": [{"n": x["n"], "related": "no" if x["n"] in (p["posts"][0]["n"],) else "yes"} for x in p["posts"]]},
              read=lambda p: read(on(p["posts"], 0)))
    post = stage_of(world, was)
    world.change(world.record, set_stage(post, told))
    no_pass(world, capsys, f"post {post}")


@pytest.mark.parametrize("edit", [
    lambda d: d["claims"].clear(), lambda d: d["claims"][0].update(post=40), lambda d: d["claims"][0].update(id=7), lambda d: d["read"].pop(),
    lambda d: d["read"].append(d["read"][0]), lambda d: d["read"][0].update(id=40), lambda d: d["read"].clear(),
    lambda d: d["dropped_claims"].append({"post": d["read"][1]["id"], "problem": "not_supported"}),
    lambda d: d["dropped_claims"].append({"post": d["claims"][0]["post"], "problem": "post_unknown"}),
    lambda d: d["dropped_claims"].append({"post": 40, "problem": "quote_missing"}),
    lambda d: d["dropped_claims"].append({"post": 40, "problem": "GİZLİMETİN"}), lambda d: d["dropped_claims"].append({"problem": "same_id"})])
def test_reading_and_claims_that_contradict_each_other_are_no_pass(world, capsys, edit):
    world.change(world.record, edit)
    no_pass(world, capsys, "")


def test_a_claim_beside_the_others_on_an_unread_post_is_seen(world, capsys):
    """The post's own stage is told rightly, so only the claim gives it away."""
    unread = stage_of(world, "not_chosen_to_read")
    world.change(world.record, lambda d: d["claims"].append({"id": 2, "post": unread}))
    no_pass(world, capsys, "not read")


def test_a_post_taken_out_of_read_with_its_stage_changed_to_match_is_seen(world, capsys):
    post = stage_of(world, "read_without_claim")
    world.change(world.record, lambda d: (d.update(read=[p for p in d["read"] if p["id"] != post]), set_stage(post, "not_chosen_to_read")(d)))
    no_pass(world, capsys, "number of posts read")


def test_a_post_judged_unrelated_cannot_stand_among_those_read(world, capsys):
    post, unrelated = stage_of(world, "read_without_claim"), stage_of(world, "judged_unrelated")
    world.change(world.record, lambda d: ([p.update(id=unrelated) for p in d["read"] if p["id"] == post], set_stage(post, "not_chosen_to_read")(d)))
    no_pass(world, capsys, "had not let through")


def test_posts_read_in_another_order_are_seen_when_none_had_to_be_chosen(world, capsys):
    world.ask({"max_read": 10})
    world.change(world.record, lambda d: d["read"].reverse())
    no_pass(world, capsys, "order of sorting")


# what Agent 5 really does on the way out early, or skips, must go on passing

REAL = {
    "nothing found": (dict(plan=plan([["zeppelin*"]], [["kömür*"], ["uçurtma*"]]), more={"searches": []}), {}, None),
    "found nothing in the period": (dict(plan=plan([["sakin*"], ["göçük*"], ["hava*"]]), more={"searches": []}), {}, ["plan", "more"]),
    "only the second round searches": (dict(plan=plan([["zeppelin*"]]), read=read([])), {}, ["plan", "more", "sift", "pick", "read"]),
    "all judged unrelated": (dict(sift=lambda p: {"posts": [{"n": x["n"], "related": "no"} for x in p["posts"]]}), {}, ["plan", "more", "sift"]),
    "few enough to read all": ({}, {"max_read": 10}, ["plan", "more", "sift", "read", "check", "interpret"]),
    "no verdict counts as maybe": (dict(sift={"posts": []}), {}, ["plan", "more", "sift", "pick", "read", "check", "interpret"]),
    "no claim": (dict(read=read([])), {}, ["plan", "more", "sift", "pick", "read"]),
    "every claim stopped by code": (dict(read=lambda p: read(on(p["posts"], 0, quote="Bu alıntı haberde hiç yok, uydurma."))), {},
                                    ["plan", "more", "sift", "pick", "read"]),
    "no claim supported": (dict(check={"claims": []}), {}, ["plan", "more", "sift", "pick", "read", "check"]),
    "a claim on a post never read": (dict(read=lambda p: read([*on(p["posts"], 0), claim(2, 777, QUOTE, "Uydurma."), claim(3, 21, QUOTE, "Uydurma.")])), {},
                                     ["plan", "more", "sift", "pick", "read", "check", "interpret"]),
    "two sorting calls": (dict(plan=plan([["gizlimetin*"]])), {"max_sifted": 30}, ["plan", "more", "sift", "sift", "pick", "read", "check", "interpret"])}


@pytest.mark.parametrize("name", [n for n in REAL if n != "nothing found"])
def test_a_real_way_through_agent_5_passes(world, capsys, name):
    answers, limits, calls = REAL[name]
    assert world.ask(limits, **answers) == calls
    code, done, said = world.go(capsys)
    assert (code, done["verdict"]) == (0, "PASS"), said
    assert done["analysis"]["tokens"]["calls"] == len(calls)


def test_a_record_without_any_search_leaves_nothing_to_replay(world, capsys):
    """A real way out too: the archive had none of the words. Nothing can be run again, so it is no pass."""
    assert world.ask(**REAL["nothing found"][0]) == ["plan", "more"] and world.made.searches == []
    no_pass(world, capsys, "no search")


@pytest.mark.parametrize("claims, check, stage", [
    ((0, 0), lambda p: {"claims": [{"id": 2, "reason": "x", "supported": "yes"}]}, "claim_shown"),          # one removed, one shown: shown counts
    ((0, 0), {"claims": []}, "claim_removed")])
def test_a_post_with_several_claims_keeps_its_best_stage(world, capsys, claims, check, stage):
    world.ask(read=lambda p: read(on(p["posts"], *claims)), check=check)
    post = world.made.dropped_claims[0]["post"]
    assert world.made.trail[post]["stage"] == stage and world.go(capsys)[0] == 0
    world.change(world.record, set_stage(post, {"claim_shown": "claim_removed", "claim_removed": "claim_shown"}[stage]))
    no_pass(world, capsys, f"post {post}")


# --- privacy, paths, sameness

def test_no_text_title_address_or_search_comes_out(world, capsys):
    for change in (lambda d: None, lambda d: d.update(matched=7), lambda d: d["calls"][0].update(input=None)):
        world.change(world.record, change)
        said = world.go(capsys)[2].replace("china_coal", "")
        assert said and not [s for s in (*SECRETS, str(world.files), "http") if s.casefold() in said.casefold()]


def test_an_unforeseen_error_repeats_nothing(world, capsys, monkeypatch):
    def broken(*_):
        raise RuntimeError("GİZLİMETİN")
    monkeypatch.setattr(replay, "analyse", broken)
    code, done, said = world.go(capsys)
    assert code == 3 and done is None and "RuntimeError" in said and "GİZLİ" not in said


def test_the_systems_own_database_is_refused_by_every_way_to_it(world, capsys):
    live = config.db_path()
    soft, hard, folder = world.files / "soft.sqlite", world.files / "hard.sqlite", world.files / "folder"
    soft.symlink_to(live)
    os.link(live, hard)
    folder.symlink_to(live.parent)
    for path in (live, soft, hard, folder / live.name):
        code, done, said = world.go(capsys, db=path)
        assert (code, done) == (2, None) and "own database" in said


def test_the_usual_place_is_refused_even_when_data_dir_names_another(world, capsys, monkeypatch, tmp_path):
    home = tmp_path / "home"
    usual = home / "investment-agents-data" / "investment-agents.sqlite"
    usual.parent.mkdir(parents=True)
    usual.write_bytes(world.copy.read_bytes())
    monkeypatch.setenv("HOME", str(home))
    assert world.go(capsys, db=usual)[0] == 2


def test_without_db_nothing_is_taken_in_its_place(world, capsys):
    assert command.main(["--record", str(world.record), "--practice-dir", str(world.practice), "--out", str(world.files / "o")]) == 2
    assert world.go(capsys, db=world.files / "none.sqlite")[0] == 2 and not (world.files / "o").exists()


def test_the_report_never_lands_on_or_among_something(world, capsys):
    old, repository = world.files / "old", world.files / "repository"
    old.mkdir()
    (repository / ".git").mkdir(parents=True)
    dangling = world.files / "dangling"
    dangling.symlink_to(world.files / "nowhere")
    for out in (old, world.record, dangling, config.ROOT / "replay-out", repository / "out", world.practice / "out", config.data_dir() / "out",
                world.files / "missing" / "out"):
        code, _, said = world.go(capsys, out=out)
        assert code == 2 and "--out" in said
    assert not list(old.iterdir()) and not (config.ROOT / "replay-out").exists() and not (world.practice / "out").exists()


def test_a_copy_in_use_is_refused(world, capsys):
    world.copy.with_name(world.copy.name + "-wal").write_bytes(b"x")
    assert world.go(capsys)[0] == 2


def test_a_file_that_is_no_such_database_is_not_measurable(world, capsys):
    other = world.files / "x.sqlite"
    sqlite3.connect(other).execute("CREATE TABLE a (b)").connection.close()
    assert world.go(capsys, db=other)[0] == 3


def test_the_inputs_are_only_read_and_two_runs_say_the_same(world, capsys):
    def state():
        return {p.relative_to(world.files): hashlib.sha256(p.read_bytes()).hexdigest() for p in world.files.rglob("*")
                if p.is_file() and not p.relative_to(world.files).parts[0].startswith("out")}
    before = state()
    world.go(capsys)
    world.go(capsys)
    first, second = world.files / "out1", world.files / "out2"
    assert {p.name for p in first.iterdir()} == {"report.json", "report.txt"}
    assert all((first / name).read_bytes() == (second / name).read_bytes() for name in ("report.json", "report.txt"))
    assert state() == before


def test_no_model_is_reached(world, capsys, monkeypatch):
    from shared import ai
    from shared.radar import codex
    for module, name in ((ai, "call"), (codex, "run_process")):
        monkeypatch.setattr(module, name, lambda *a, **k: pytest.fail("a model was asked"))
    assert world.go(capsys)[0] == 0


@pytest.mark.parametrize("argv", [[], ["--db", "x"], ["--db", "a", "--db", "b", "--record", "c", "--out", "d"],
                                  ["--db", "a", "--record", "b", "--practice-dir", "c", "--out", "--force"]])
def test_wrong_usage(argv, capsys):
    assert command.main(argv) == 2 and "usage" in capsys.readouterr().out
