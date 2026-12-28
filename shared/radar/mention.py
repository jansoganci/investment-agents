"""Where the words a `v3` answer points at are, and whether they can name what the model says. No model here, and no new
linguistic rule: a mention is looked up letter for letter. The frozen tables (aliases.py) and my confirmed tags may only veto.

    quote      the mention is in the claim's passage
    context    it is in the sentence the model copied, and that sentence is in the paragraph of the passage
    (none)     anything else; the subject is kept and counted for nothing. docs/RADAR_EXTRACT_V3.md, section 3."""

from __future__ import annotations

import re

from shared.radar import aliases, checks, evidence

MAX_WORDS = 6               # a name, not a sentence
_APOSTROPHE = re.compile(r"'[^\W\d_]+")


def whole(mention: str, text: str) -> bool:
    """Is it in the text as whole words? "altın" is not in "altında"; an apostrophe ends a word ("Şili'de")."""
    return bool(mention) and re.search(rf"(?<![^\W_]){re.escape(mention)}(?![^\W_])", text) is not None


def usable(mention: str | None) -> str:
    """The mention as it is looked for, or "" when there is nothing that could be a name."""
    text = checks.plain(mention or "")
    return text if 2 <= len(text) and len(text.split()) <= MAX_WORDS else ""


def place(subject: dict, quote: str, title: str | None, source: str, article_kind: str) -> tuple[str | None, str | None]:
    """(where the mention supports the claim: "quote", "context" or None; the reason when it is None)."""
    mention = usable(subject.get("mention"))
    if not mention:
        return None, "mention_missing"
    if whole(mention, quote) and quote in checks.plain(source):
        return "quote", None
    context = checks.plain(subject.get("context_quote") or "")
    if context and quote and whole(mention, context):
        if any(quote in paragraph and context in paragraph for paragraph in map(checks.plain, source.split("\n"))):
            return "context", None
    if article_kind != "bulletin" and whole(mention, checks.plain(title or "")):
        return None, "mention_title_only"          # recorded, not counted: measured in the evaluation
    if whole(mention, checks.plain(source)) or whole(mention, checks.plain(title or "")):
        return None, "mention_not_local"
    return None, "mention_not_found"


def without_endings(name: str) -> str:
    """A proper noun as compared: "Glencore'un" is "Glencore"."""
    return _APOSTROPHE.sub("", checks.plain(name))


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
