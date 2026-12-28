"""Where a claim's commodity, region, sector or company is supported: in its own passage or clearly around it. A name somewhere
else in a post says nothing about this claim.

    quote      the passage names it
    context    the passage names none of its kind; the sentence holding it, or one of the two before it in the same paragraph,
               names this one and no other (the nearest sentence that names any decides)
    topic      nothing nearby names any; the title or a tag names it and the whole post names no other (never in a
               bulletin, whose items are unrelated)
    None       not supported: the claim is flagged, keeps the entity for review and gives it no counted direction

When unsure the answer is None. docs/RADAR_ENRICHMENT.md."""

from __future__ import annotations

import re

from shared.radar import checks, wording

BACK = 2                                                      # sentences looked back, inside the paragraph
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÇĞİÖŞÜ0-9\"'(])")

# what can also stand where the metric would, when a passage is about several assets
_ALSO = {"supply_volume": r"grev|kesinti|durd|kapan|kapat"}

# names that are one thing for this purpose: the other one beside it is no competitor
RELATED = {"natural gas": {"lng"}, "lng": {"natural gas"}, "coking coal": {"coal"}}


def around(source: str, start: int, length: int) -> list[str]:
    """[the sentence(s) holding the passage, then the ones before in its first paragraph, nearest first]. `start` is the
    place in the plain text (checks.plain), -1 when the passage is not there."""
    if start < 0:
        return []
    offset = 0
    holding, before = [], []
    for paragraph in (source or "").split("\n"):
        text = checks.plain(paragraph)
        if not text:
            continue
        earlier: list[str] = []
        for sentence in _SENTENCE_END.split(text):
            end = offset + len(sentence)
            if end > start and offset < start + length:
                if not holding:
                    before = earlier[::-1][:BACK]
                holding.append(sentence)
            earlier.append(sentence)
            offset = end + 1
    return [" ".join(holding), *before] if holding else []


def _others(name: str, found: set) -> set:
    return found - {name} - RELATED.get(name, set())


def _metric_is_anothers(name: str, claim: dict, find) -> bool:
    """In a passage about several assets, is the clause holding the claim's metric about another one?"""
    metric = claim.get("metric")
    pattern = "|".join(p for p in (wording.METRIC_WORDS.get(metric), _ALSO.get(metric)) if p)
    if not pattern:
        return False
    measured = [p for p in wording.clauses(claim.get("quote") or "") if re.search(rf"\b(?:{pattern})", p)]
    named = [find(p) for p in measured]
    return bool(named) and not any(name in found for found in named) and any(_others(name, found) for found in named)


def support(name: str, claim: dict, find, *, levels: list[str], title: str, tags: str, text: str) -> str | None:
    """`find(text)` = the names of this kind that a text mentions; `levels` = `around(…)`."""
    said = find(claim.get("quote") or "")
    if name in said:
        if claim.get("kind") != "observation" and _others(name, said) and _metric_is_anothers(name, claim, find):
            return None
        return "quote"
    if said:                                                   # the passage is about something else of this kind
        return None
    for level in levels:
        found = find(level)
        if found:
            return "context" if name in found and not _others(name, found) else None
    if (claim.get("article_kind") != "bulletin" and name in find(f"{title}. {tags}")
            and not _others(name, find(f"{title}. {text}. {tags}"))):
        return "topic"
    return None


def supported(subject: dict, reasons) -> bool:
    """May a stored subject count? One stored before this check has no `evidence`: it counts unless its claim was flagged for
    a name the post does not have."""
    if "evidence" in subject:
        return subject["evidence"] is not None
    return not (subject["type"] in ("commodity", "region", "sector") and "entity_not_named" in (reasons or ()))
