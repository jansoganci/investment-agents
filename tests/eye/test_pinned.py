"""What a pass asks and saves, written down before the scan records were added (P1): recording must not change either."""

from agents.eye import http, run, tags
from shared.ai.fake import FakeAI

from .helpers import EMTIA_FULL, EMTIA_GATED, page
from .test_run import DR, EM, Web, first_run, go


def test_a_mixed_pass_asks_and_saves_the_same(db, env, monkeypatch):
    web = Web()
    first_run(db, web, em=("old-1",))
    names = ["a", "cut", "gloss", "gone", "server", "z"]
    web.set_sitemap(EM, ["old-1", *names], {n: f"2026-10-1{i + 2}T00:00:00Z" for i, n in enumerate(names)})
    u = {n: f"{EM.base}/{n}/" for n in names}
    web.pages.update({u["a"]: EMTIA_FULL, u["cut"]: EMTIA_GATED, u["gone"]: 410, u["server"]: 500, u["z"]: EMTIA_FULL,
                      u["gloss"]: page('<article class="ghost-content"><p>x</p></article>', tags=("Emtia Sözlüğü",))})
    fake = FakeAI(lambda job, system, prompt: [] if "TAGS:\n" in prompt else "One sentence.").install(monkeypatch)
    web.calls.clear()
    result = go(db, web, ai_stage=True, seclist=tags.SecList(lambda: []))
    assert [url for url, _ in web.calls] == [EM.posts_sitemap, DR.posts_sitemap, *u.values()]
    assert [bool(cookie) for _, cookie in web.calls] == [False, False] + [True] * 6
    seen = dict(db.execute("SELECT url, how FROM eye_seen WHERE how != 'baseline'").fetchall())
    assert seen == {u["a"]: "read", u["cut"]: "text_missing", u["gloss"]: "glossary", u["gone"]: "gone", u["z"]: "read"}
    assert db.execute("SELECT url, text_missing, sentence, length(full_text) > 0 FROM articles ORDER BY id").fetchall() == [
        (u["a"], 0, "One sentence.", 1), (u["cut"], 1, None, 0), (u["z"], 0, "One sentence.", 1)]
    t = result.tally["emtia"]
    assert (t.read, t.text_missing, t.glossary, t.gone, t.failed) == (2, 1, 1, 1, 1)
    assert sum("TAGS:\n" not in prompt for _, _, prompt in fake.calls) == 2


def test_a_tripped_guard_asks_only_the_sitemaps_and_marks_nothing(db):
    web = Web()
    first_run(db, web, em=("old-1",))
    web.set_sitemap(EM, ["old-1", *[f"n{i}" for i in range(6)]])
    web.calls.clear()
    try:
        go(db, web, guard=5)
    except run.PassStopped as error:
        assert "6 new addresses (the limit is 5)" in str(error)
    else:
        raise AssertionError("the guard did not trip")
    assert [url for url, _ in web.calls] == [EM.posts_sitemap, DR.posts_sitemap]
    assert db.execute("SELECT count(*) FROM eye_seen WHERE how != 'baseline'").fetchone() == (0,)


def test_a_block_stops_at_once(db):
    web = Web()
    first_run(db, web, em=("old-1",))
    web.set_sitemap(EM, ["old-1", "a", "b"])
    web.pages[f"{EM.base}/a/"] = http.Blocked("429")
    web.calls.clear()
    try:
        go(db, web)
    except run.PassStopped as error:
        assert "blocked us: 429" in str(error)
    else:
        raise AssertionError("the block did not stop the pass")
    assert [url for url, _ in web.calls][-1] == f"{EM.base}/a/"
