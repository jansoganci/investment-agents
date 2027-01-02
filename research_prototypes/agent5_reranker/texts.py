"""What a model sees of a post: its title and one window of its text (docs/AGENT5_RERANKER.md, "What the model reads").

Fixed before any result. Every post gives exactly one window of at most `SIZE` characters, so a long post gets no more chances than a
short one. The text is the post's own, letter for letter; only its two ends are chosen."""

from __future__ import annotations

import random
import re
from collections import Counter
from dataclasses import dataclass

from research_prototypes.agent5_replay.inputs import NotMeasurable, Record
from research_prototypes.agent5_reranker.worker.worker import window
from shared.radar import find

SIZE = 900
# how the window of a post was chosen; the report counts them
RULES = {"whole_text": "the text is no longer than a window", "best_search": "around the passage of the search that ranks the post highest",
         "later_search": "that search matched only the title or its passage was not found: the next best one",
         "title_only": "no search matched the text: its beginning", "not_located": "no passage was found in the text again: its beginning",
         "no_text": "the post has no text: the title alone"}
_MORE = "…"                           # `find` sets it where a passage is cut


@dataclass(frozen=True)
class Text:
    title: str
    body: str
    match: tuple[int, int]            # the matching part inside `body`
    rule: str
    lost_passages: int = 0            # passages of this post that could not be found in its text
    repeated: bool = False            # the passage stands more than once: the first place counts


def hits(archive: find.Archive, record: Record, lists: list[list[int]]) -> dict[int, list[tuple[int, int, str | None]]]:
    """Every post → (rank, number of the search, passage), best rank first, then the lower number. The replay keeps no passages, so the searches
    run once more; they must give the same posts in the same order."""
    out: dict[int, list] = {}
    for number, (wanted, posts) in enumerate(zip(record.searches, lists, strict=True), 1):
        found = archive.find([wanted["search"]], since=record.since, until=record.until).results
        if [r["id"] for r in found] != posts:
            raise NotMeasurable(f"search {number} gave other posts when its passages were read")
        for r in found:
            out.setdefault(r["id"], []).append((r["rank"], number, r["passage"]))
    return {post: sorted(by, key=lambda hit: hit[:2]) for post, by in out.items()}


def locate(passage: str, body: str) -> tuple[int, int, bool] | None:
    """(start, end, more than once?) of a passage in the post's own text.

    `find` gives a passage in the post's own letters, with every gap as one space and "…" where it was cut. So gaps of any width are
    allowed here and nothing else: no folding, no guessing. As the post may have a "…" of its own, the passage is first looked for as it is."""
    for words in (passage, passage.removeprefix(_MORE), passage.removesuffix(_MORE), passage.removeprefix(_MORE).removesuffix(_MORE)):
        if words.split():
            places = list(re.finditer(r"\s+".join(map(re.escape, words.split())), body))
            if places:
                return places[0].start(), places[0].end(), len(places) > 1
    return None


def prepare(post: find.Post, by: list[tuple[int, int, str | None]]) -> Text:
    """`by`: the searches that found the post, as `hits` orders them."""
    title, body = post.title, post.text
    if not body.strip():
        return Text(title, "", (0, 0), "no_text")
    lost, place, rule = 0, None, "title_only"
    for turn, (_, _, passage) in enumerate(by):
        place = locate(passage, body) if passage is not None else None
        if place:
            rule = "later_search" if turn else "best_search"
            break
        if passage is not None:
            lost, rule = lost + 1, "not_located"
    start, end, repeated = place or (0, 0, False)
    if len(body) <= SIZE:
        return Text(title, body, (start, end), "whole_text", lost, repeated)
    a, b = window(body, start, end, SIZE)
    return Text(title, body[a:b], (max(start, a) - a, min(max(end, a), b) - a), rule, lost, repeated)


def count(texts: dict[int, Text], posts: dict[int, find.Post]) -> dict:
    """For the report: numbers only."""
    rules = Counter(t.rule for t in texts.values())
    return {"documents": len(texts), "window": SIZE, "rules": {rule: rules[rule] for rule in RULES},
            "passages_not_located": sum(t.lost_passages for t in texts.values()), "posts_with_a_passage_not_located": sum(t.lost_passages > 0 for t in texts.values()),
            "passage_repeated_in_the_text": sum(t.repeated for t in texts.values()),
            "partly_readable_posts": sum(posts[n].text_status == "cut" for n in texts), "posts_without_a_title": sum(not t.title.strip() for t in texts.values())}


def references(posts) -> dict[int, str]:
    """A made-up name for every post, in an order that says nothing about rank, search or day."""
    order = sorted(posts)
    random.Random(0).shuffle(order)
    return {post: f"c{n:04d}" for n, post in enumerate(order, 1)}


def pairs(texts: dict[int, Text], names: dict[int, str]) -> list[dict]:
    """All that leaves for the worker, besides the question. `match` only says which part must survive when a text has too many tokens."""
    return [{"ref": name, "title": texts[post].title, "body": texts[post].body, "match": list(texts[post].match)} for post, name in names.items()]
