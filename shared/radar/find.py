"""Word search over the stored posts (docs/RADAR_SEARCH.md, step 1). No model, no new dependency, nothing is written.

    archive = find.open_archive()                                   # reads the posts once, a few seconds
    archive.find(["bakir* AND arz*", "bakir* AND maden*"], since="2026-11-01", tag="Bakır")
    archive.find(["platin*"])                                       # the same index again

The index lives in memory, so it can never be older than the posts it was built from, and the database gets no new table. An `Archive`
is a snapshot: posts saved after it was opened are in the next one.

A search is written in SQLite's FTS5 language: `AND`, `OR`, `NOT` in capitals, `"two words"` together, `komur*` for every ending.
Several searches are joined with OR into one query, so there is one order (BM25; the title weighs more than the text)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date

from agents.eye.extract import _TR
from shared import clock
from shared import db as dbmod
from shared.radar import view

READS = {"articles": {"id", "url", "site", "title", "published_at", "tags", "sentence", "companies", "full_text", "text_missing", "created_at"},
         "tags": {"tag", "kind", "maps_to", "us_listed", "status"}}
TITLE_WEIGHT, TEXT_WEIGHT = 5.0, 1.0
PASSAGE_WORDS = 30
_START, _END, _MORE = "\x02", "\x03", "\x04"            # around a match, and where a passage is cut: never part of a post


class BadSearch(ValueError):
    """The search cannot be understood. The message says which part."""


@dataclass
class Post:
    id: int
    day: str                      # the Istanbul day of publication, or of saving when the date is unknown
    published_at: str | None
    title: str
    source: str
    url: str
    sentence: str | None          # Eye's one English sentence
    tags: list[str]
    companies: list[str]
    text_status: str              # "full" | "cut": only a part of the post was readable
    text: str = field(repr=False)
    tag_names: set[str] = field(repr=False)         # what `tag` and `company` are compared with
    company_names: set[str] = field(repr=False)


@dataclass
class Found:
    searches: list[str]
    since: str | None
    until: str | None
    tag: str | None
    company: str | None
    archive: dict                 # {"posts", "from", "to"}: what was searched
    total: int                    # every match, also those a limit leaves out
    results: list[dict]           # best first
    notes: list[str]

    def to_dict(self) -> dict:
        return {"searches": self.searches, "from": self.since, "to": self.until, "tag": self.tag, "company": self.company,
                "archive": self.archive, "total": self.total, "returned": len(self.results), "cut": len(self.results) < self.total,
                "notes": self.notes, "results": self.results}


def _authorizer(action, table, column, *_):
    if action == sqlite3.SQLITE_READ:
        return sqlite3.SQLITE_OK if column in READS.get(table, ()) else sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION) else sqlite3.SQLITE_DENY


def open_archive() -> Archive:
    """The posts of the system's database, read through a connection that sees nothing but posts and tags."""
    conn = dbmod.connect_readonly()
    try:
        conn.set_authorizer(_authorizer)
        return Archive(conn)
    finally:
        conn.close()


def fold(text: str) -> str:
    """Turkish letters plain, one letter for one letter: FTS5 alone does not see that "altın" and "ALTIN" are one word."""
    return text.translate(_TR)


def _name(text: str) -> str:
    return " ".join(fold(text).casefold().split())


def _day(text: str | None) -> str | None:
    if text is None:
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise BadSearch(f"{text!r} is not a day; write it as 2026-12-30") from None


class Archive:
    def __init__(self, conn: sqlite3.Connection):
        """Reads every post through `conn`, which is not needed afterwards."""
        known = {r[0]: {"kind": r[1], "maps_to": r[2], "us_listed": r[3], "status": r[4]}
                 for r in conn.execute("SELECT tag, kind, maps_to, us_listed, status FROM tags")}
        self.posts = {row[0]: _post(row, known) for row in conn.execute(
            "SELECT id, url, site, title, published_at, tags, sentence, companies, full_text, text_missing, created_at FROM articles")}
        self._index = sqlite3.connect(":memory:")
        self._index.execute("CREATE VIRTUAL TABLE posts USING fts5(title, text, tokenize = 'unicode61 remove_diacritics 2')")
        self._index.executemany("INSERT INTO posts (rowid, title, text) VALUES (?, ?, ?)",
                                ((p.id, fold(p.title), fold(p.text)) for p in self.posts.values()))

    def find(self, searches: list[str], *, since: str | None = None, until: str | None = None, tag: str | None = None,
             company: str | None = None, limit: int | None = None) -> Found:
        """Every match in the period, best first. `tag`: a tag of the site, or what Eye mapped it to ("Bakır", "copper"). `company`: a
        name or a ticker. `limit` shortens the list, never `total`."""
        since, until = _day(since), _day(until)
        if since and until and since > until:
            raise BadSearch(f"the period ends ({until}) before it begins ({since})")
        if limit is not None and limit < 1:
            raise BadSearch("the limit must be at least 1")
        query = self._query(searches)
        wanted_tag, wanted_company = _name(tag or ""), _name(company or "")
        rows = self._index.execute(f"SELECT rowid, bm25(posts, {TITLE_WEIGHT}, {TEXT_WEIGHT}) FROM posts WHERE posts MATCH ?", (query,))
        matches = [(score, self.posts[number]) for number, score in rows
                   if (not since or self.posts[number].day >= since) and (not until or self.posts[number].day <= until)
                   and (not wanted_tag or wanted_tag in self.posts[number].tag_names)
                   and (not wanted_company or wanted_company in self.posts[number].company_names)]
        matches.sort(key=lambda m: (m[1].day, m[1].id), reverse=True)        # equally good: the newest first
        matches.sort(key=lambda m: m[0])
        results = [self._result(rank, score, post, query) for rank, (score, post) in enumerate(matches[:limit], 1)]
        return Found(list(searches), since, until, tag, company, self._extent(), len(matches), results,
                     self._notes(since, until, tag, company))

    def _query(self, searches: list[str]) -> str:
        if isinstance(searches, str) or not searches:
            raise BadSearch("a list of at least one search is needed")
        for search in searches:
            if not search.strip():
                raise BadSearch("a search is empty")
            try:                                           # each on its own, so that the message can name the wrong one
                self._index.execute("SELECT rowid FROM posts WHERE posts MATCH ? LIMIT 1", (fold(search),)).fetchall()
            except sqlite3.OperationalError as error:
                raise BadSearch(f"the search {search!r} cannot be read ({error}). Words with a sign in them (' - . %) go in "
                                'double quotes: "Çin\'in"') from None
        return " OR ".join(f"({fold(search)})" for search in searches)

    def _result(self, rank: int, score: float, post: Post, query: str) -> dict:
        return {"rank": rank, "id": post.id, "day": post.day, "published_at": post.published_at, "title": post.title, "source": post.source,
                "url": post.url, "sentence": post.sentence, "tags": post.tags, "companies": post.companies,
                "text_status": post.text_status, "passage": self._passage(post, query), "score": round(-score, 4)}

    def _passage(self, post: Post, query: str) -> str | None:
        """The words around the best match, as the post writes them; None when only the title matched."""
        (cut,), = self._index.execute(f"SELECT snippet(posts, 1, ?, ?, ?, {PASSAGE_WORDS}) FROM posts WHERE posts MATCH ? AND rowid = ?",
                                      (_START, _END, _MORE, query, post.id))
        if _START not in cut:
            return None
        plain = cut.replace(_START, "").replace(_END, "")
        words = plain.strip(_MORE)
        at = fold(post.text).find(words)                   # folding keeps the length, so the place is the same in the real text
        passage = " ".join(post.text[at:at + len(words)].split())
        return ("…" if plain.startswith(_MORE) else "") + passage + ("…" if plain.endswith(_MORE) else "")

    def _extent(self) -> dict:
        days = [p.day for p in self.posts.values()]
        return {"posts": len(days), "from": min(days, default=None), "to": max(days, default=None)}

    def _notes(self, since, until, tag, company) -> list[str]:
        """Why an empty or short answer may say less than it seems to."""
        notes, extent = [], self._extent()
        if tag and not any(_name(tag) in p.tag_names for p in self.posts.values()):
            notes.append(f"No post of the archive has the tag {tag!r}.")
        if company and not any(_name(company) in p.company_names for p in self.posts.values()):
            notes.append(f"No post of the archive has the company {company!r}.")
        if extent["posts"] and since and since < extent["from"]:
            notes.append(f"The archive begins on {extent['from']}: nothing before it can be found.")
        return notes


def _post(row: tuple, known: dict) -> Post:
    number, url, site, title, published, tags, sentence, companies, text, missing, created = row
    tags, companies = view._names(tags), view._names(companies)
    tag_names, company_names = {_name(t) for t in tags}, {_name(c) for c in companies}
    for name in tags + companies:
        entity = view.entity_of(name, known[name]) if name in known and known[name]["status"] == "confirmed" else None
        if entity:                                         # a ticker is only a company: GOLD the share is not gold
            (company_names if entity[0] == "company" else tag_names).update((_name(name), _name(entity[1])))
    moment = view._moment(published)
    return Post(number, view.window_day(published, created), clock.utc_iso(moment) if moment else None, title or "", site, view.plain_url(url),
                sentence, tags, companies, "cut" if missing else "full", text or "", tag_names, company_names)


def lines(found: Found) -> list[str]:
    """For reading."""
    period = f"{found.since or 'the beginning'} … {found.until or 'today'}"
    limits = "".join(f" · {name}: {value}" for name, value in (("tag", found.tag), ("company", found.company)) if value)
    shown = f", the best {len(found.results)} shown (--all shows every one)" if len(found.results) < found.total else ""
    out = [f"Search: {' OR '.join(found.searches)}", f"Period: {period}{limits}",
           f"Matches: {found.total}{shown}. Archive: {found.archive['posts']} posts, {found.archive['from']} … {found.archive['to']}.",
           *found.notes]
    for r in found.results:
        about = ", ".join(r["tags"] + [c for c in r["companies"] if c not in r["tags"]])
        out += ["", f"{r['rank']}. {r['title'] or '(no title)'}",
                f"   {r['day']}{'' if r['published_at'] else ' (day it was saved)'} · {r['source']} · id {r['id']}"
                + (f" · {about}" if about else "") + (" · only a part of the post was readable" if r["text_status"] == "cut" else ""),
                f"   {r['url']}"]
        out += [f"   Eye: {r['sentence']}"] if r["sentence"] else []
        out += [f"   Passage: {r['passage']}"] if r["passage"] else []
    return out


def as_json(found: Found) -> str:
    return json.dumps(found.to_dict(), ensure_ascii=False, indent=1)
