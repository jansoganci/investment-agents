"""The code checks of an extracted claim. No model here. A rejected claim is stored with its reason and never used; a flagged one
is used with low confidence. What code cannot check (does the passage mean what the claim says, causality, is the report true) is
not checked here: docs/RADAR_ENRICHMENT.md."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

from shared.bulletin import check
from shared.radar import aliases, extract, wording
from shared.radar.extract import MAX_CLAIMS, MAX_CLAIMS_BULLETIN

QUOTE_MIN, QUOTE_MAX = 20, 300
REJECT = {"quote_missing", "quote_length", "value_not_in_quote", "advice", "too_many_claims"}
NO_CHANGE = ("unchanged", "continues")          # extract.v4 movements that move nothing

_PLAIN = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "´": "'", "`": "'", "“": '"', "”": '"', "«": '"', "»": '"',
                        "–": "-", "—": "-", "−": "-"})
def plain(text: str) -> str:
    """The same words with spaces, apostrophes and dashes written one way, so that a copied passage is found."""
    return " ".join(unicodedata.normalize("NFKC", text or "").translate(_PLAIN).split())


def locate(quote: str | None, source: str) -> int:
    """Where the passage starts in the source (both made plain), or -1."""
    wanted = plain(quote or "")
    return plain(source).find(wanted) if wanted else -1


def event_day(value: str | None, published_day: str | None) -> tuple[str | None, bool]:
    """(the day or None, was it implausible?): not after the post, not more than a year before it."""
    if not value:
        return None, False
    try:
        day = date.fromisoformat(value)
        published = date.fromisoformat(published_day) if published_day else None
    except ValueError:
        return None, True
    if published and not published - timedelta(days=366) <= day <= published:
        return None, True
    return day.isoformat(), False


def _is_the_asset(product: str, subjects: list) -> bool:
    """Is the "narrower product" only another name of one of the claim's assets?"""
    named = aliases.group("commodity", product)[0] or " ".join(product.split()).lower()
    return any(s["type"] == "commodity" and named == (aliases.group("commodity", s["name"])[0] or s["name"].lower())
               for s in subjects)


def check_claim(claim: dict, number: int, article_kind: str, source: str, published_day: str | None,
                worded: bool = True) -> dict:
    """The claim with `verdict` (accepted / flagged / rejected), `reasons`, `quote_start` and a checked `happened_on`.
    Entity reasons are added by the caller (entities.py) through `finish`."""
    reasons = []
    if number > (MAX_CLAIMS_BULLETIN if article_kind == "bulletin" else MAX_CLAIMS):
        reasons.append("too_many_claims")
    quote = plain(claim.get("quote") or "")
    start = locate(quote, source)
    if start < 0:
        reasons.append("quote_missing")
    elif not QUOTE_MIN <= len(quote) <= QUOTE_MAX:
        reasons.append("quote_length")
    value = plain(claim.get("value_text") or "")
    if value and (value not in quote or check.missing_in_sources(value, [quote])):
        reasons.append("value_not_in_quote")
    if check.advice_problem(quote):
        reasons.append("advice")
    day, wrong = event_day(claim.get("happened_on"), published_day)
    if wrong:
        reasons.append("date_implausible")
    if claim.get("movement") in NO_CHANGE and (claim.get("effect") or "none") != "none":
        # "exports continue" is not more supply: what did not change moves nothing
        claim = {**claim, "effect": "none"}
        reasons.append("effect_without_change")
    if claim.get("product") and _is_the_asset(claim["product"], claim["subjects"]):
        claim = {**claim, "product": None}                   # "copper" is not a narrower product than copper
    found = wording.reasons({**claim, "quote": quote})
    if claim.get("movement") in ("resumes", "stops"):        # said with verbs of starting and stopping, not of rising
        found = [r for r in found if r != "change_word_mismatch"]
    reasons += found if worded else [r for r in found if r == "effect_change_mismatch"]       # two fields, no language
    cause = claim.get("cause_quote")
    if cause and locate(cause, source) < 0:                  # a cause the post does not have is not kept as evidence
        claim = {**claim, "cause_quote": None}
    return {**claim, "quote": quote or None, "quote_start": start, "happened_on": day, "reasons": reasons}


def compared(claim: dict, title: str | None, source: str) -> dict:
    """A length of comparison stands only on words of the post that are in the passage, its paragraph or the title. Without
    them the length is not known. Call after `check_claim`: it reads the plain quote."""
    if claim.get("compared_to") not in extract.LENGTHS:
        return claim
    words, quote = plain(claim.get("compared_words") or "").casefold(), claim.get("quote") or ""
    places = [quote, plain(title or "")] + [text for text in map(plain, source.split("\n")) if quote and quote in text]
    if words and any(re.search(rf"(?<!\w){re.escape(words)}(?!\w)", place.casefold()) for place in places):
        return claim
    return {**claim, "compared_to": extract.UNSTATED}


def finish(claim: dict) -> dict:
    """The verdict, once every reason is in."""
    reasons = claim["reasons"]
    claim["verdict"] = "rejected" if REJECT & set(reasons) else "flagged" if reasons else "accepted"
    return claim
