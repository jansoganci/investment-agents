"""Where the words a `v3` answer points at are, and whether they can name what the model says. No model here, and no new
linguistic rule: a mention is looked up letter for letter. The frozen tables (aliases.py) and my confirmed tags may only veto.

    quote      the mention is in the claim's passage
    context    it is in the sentence the model copied, and that sentence is in the paragraph of the passage
    topic      extract.v4: the sentence is in an earlier paragraph, or is the title, however far; never across a bulletin.
               A name written only in a later paragraph is not carried back: that is most often the next subject
    (none)     anything else; the subject is kept and counted for nothing. docs/RADAR_EXTRACT_V3.md, section 3.

extract.v4 (docs/RADAR_EXTRACT_V4.md, section 4) also asks that nothing else of the same kind can be meant. Words in the
passage that point back to the name (`refers_by`, coreference): no other one is named from the sentence to the passage. No
such words (an implicit subject): no other one is named anywhere in the post."""

from __future__ import annotations

import re

from agents.eye.tags import tokens
from shared.radar import aliases, checks, evidence

MAX_WORDS = 6               # a name, not a sentence
_APOSTROPHE = re.compile(r"'[^\W\d_]+")
_NEXT_WORD = re.compile(r"(?:\s&\s|[ -])([^\W\d_]+)((?:'[^\W\d_]+)?)")
_PLACE_ENDING = re.compile(r"'(?:[dt][ae](?:ki|n)?|y?[ae])$")          # "Şili'deki", "Peru'da": where, not who
_OFFICERS = {"CEO", "CFO", "COO"}


def whole(mention: str, text: str) -> bool:
    """Is it in the text as whole words? "altın" is not in "altında"; an apostrophe ends a word ("Şili'de")."""
    return bool(mention) and re.search(rf"(?<![^\W_]){re.escape(mention)}(?![^\W_])", text) is not None


def usable(mention: str | None) -> str:
    """The mention as it is looked for, or "" when there is nothing that could be a name."""
    text = checks.plain(mention or "")
    return text if 2 <= len(text) and len(text.split()) <= MAX_WORDS else ""


def place(subject: dict, quote: str, title: str | None, source: str, article_kind: str,
          rival=None) -> tuple[str | None, str | None]:
    """(where the mention supports the claim: "quote", "context", "topic" or None; the reason when it is None).
    `rival(text)` = the text names another candidate of this subject's kind. It is given for extract.v4; without it (v3) the
    context stays inside the paragraph of the passage."""
    mention = usable(subject.get("mention"))
    if not mention:
        return None, "mention_missing"
    if whole(mention, quote) and quote in checks.plain(source):
        return "quote", None
    context = checks.plain(subject.get("context_quote") or "")
    if rival:
        found = _linked(mention, context, subject, quote, title, source, article_kind, rival)
        if found:
            return found
    elif context and quote and whole(mention, context):
        if any(quote in paragraph and context in paragraph for paragraph in map(checks.plain, source.split("\n"))):
            return "context", None
    if article_kind != "bulletin" and whole(mention, checks.plain(title or "")):
        return None, "mention_title_only"          # recorded, not counted: measured in the evaluation
    if whole(mention, checks.plain(source)) or whole(mention, checks.plain(title or "")):
        return None, "mention_not_local"
    return None, "mention_not_found"


def referring(subject: dict, quote: str) -> str:
    """The words of the passage that point back to the subject, or "" when the model gave none that are really there."""
    words = checks.plain(subject.get("refers_by") or "")
    return words if words and whole(words, quote) else ""


def _linked(mention: str, context: str, subject: dict, quote: str, title: str | None, source: str, article_kind: str,
            rival) -> tuple[str | None, str | None] | None:
    """A name written outside the passage (extract.v4); None when there is no written support to judge."""
    paragraphs = [checks.plain(title or "")] + [text for text in map(checks.plain, source.split("\n")) if text]
    end = next((i for i, text in enumerate(paragraphs) if i and quote and quote in text), None)
    start = next((i for i, text in enumerate(paragraphs[: (end or 0) + 1])         # written before the passage, or with it
                  if i and context and context in text and whole(mention, context)), None)
    if start is None and whole(mention, paragraphs[0]):
        start = 0                                                  # the title is the first line of the post
    if start is None or end is None or (article_kind == "bulletin" and start != end):
        return None
    near = start == end or referring(subject, quote)               # else: nothing points, so the whole post must agree
    span = paragraphs[start:end + 1] if near else paragraphs
    if any(rival(text) for text in span):
        return None, "reference_competing"
    return ("context" if start == end else "topic"), None


def without_endings(name: str) -> str:
    """A proper noun as compared: "Glencore'un" is "Glencore"."""
    return _APOSTROPHE.sub("", checks.plain(name))


def _sentence_cased(line: str) -> bool:
    """A headline written In Title Case does not show where a name ends."""
    return any(word[0].islower() for word in line.split())


def longer_name(name: str, texts) -> str | None:
    """A longer name the post writes that begins with this one ("Glencore Nickel" for "Glencore"), or None: the capitalised
    words right after it, unless an ending closed the name first. Legal words make no other name, and neither does a listed
    place that says where ("Glencore Şili'deki")."""
    if not name:
        return None
    start = re.compile(rf"(?<![^\W_]){re.escape(name)}(?![^\W_'])")
    for line in (checks.plain(part) for text in texts for part in (text or "").split("\n")):
        if not _sentence_cased(line):
            continue
        for found in start.finditer(line):
            end, last = found.end(), None
            while following := _NEXT_WORD.match(line, end):
                word, ending = following.groups()
                if (not word[0].isupper() or word in _OFFICERS
                        or _PLACE_ENDING.search(ending) and _named("region", word + ending)):
                    break
                last, end = following.end(1), following.end()
                if ending:
                    break
            if last and tokens(line[found.start():last]) != tokens(name):
                return line[found.start():last]
    return None


def _named(kind: str, text: str) -> set[str]:
    found = aliases.words(text)
    return {canonical for canonical in aliases.TABLES[kind] if aliases.mentions(kind, canonical, found)}


def veto(kind: str, canonical: str, mention: str, quote: str, tagged: str | None = None) -> str | None:
    """A reason why a listed asset cannot be what these words say, or None. `tagged` = the listed name a confirmed tag of mine
    gives the mention."""
    if tagged and tagged != canonical and tagged not in evidence.RELATED.get(canonical, set()):
        return "mention_contradicts"
    for text, reason in ((mention, "mention_contradicts"), (quote, "quote_names_other")):
        found = _named(kind, text)
        if canonical not in found and found - {canonical} - evidence.RELATED.get(canonical, set()):
            return reason
    return None
