"""The code checks of an extracted claim. No model here. A rejected claim is stored with its reason and never used; a flagged one
is used with low confidence. What code cannot check (does the passage mean what the claim says, causality, is the report true) is
not checked here: docs/RADAR_ENRICHMENT.md."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

from shared.bulletin import check
from shared.radar.extract import MAX_CLAIMS, MAX_CLAIMS_BULLETIN

QUOTE_MIN, QUOTE_MAX = 20, 300
REJECT = {"bad_value", "quote_missing", "quote_length", "value_not_in_quote", "advice", "too_many_claims"}

_PLAIN = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "´": "'", "`": "'", "“": '"', "”": '"', "«": '"', "»": '"',
                        "–": "-", "—": "-", "−": "-"})
_RISE = re.compile(r"\b(yüksel\w*|arttı\w*|artış\w*|artar\w*|artan|artarak|sıçra\w*|tırman\w*|değer kazan\w*)")
_FALL = re.compile(r"\b(düştü\w*|düşüş\w*|düşer\w*|düşen|geril\w*|azal\w*|değer kaybet\w*)")


def plain(text: str) -> str:
    """The same words with spaces, apostrophes and dashes written one way, so that a copied passage is found."""
    return " ".join(unicodedata.normalize("NFKC", text or "").translate(_PLAIN).split())


def locate(quote: str | None, source: str) -> int:
    """Where the passage starts in the source (both made plain), or -1."""
    wanted = plain(quote or "")
    return plain(source).find(wanted) if wanted else -1


def _lower_tr(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def change_disagrees(claim: dict) -> bool:
    """A seen move whose Turkish verbs say the opposite of `change`. Only a hint: it flags, it does not reject."""
    if claim.get("kind") != "observation" or claim.get("change") not in ("up", "down"):
        return False
    quote = _lower_tr(claim.get("quote") or "")
    rise, fall = bool(_RISE.search(quote)), bool(_FALL.search(quote))
    return (claim["change"] == "up" and fall and not rise) or (claim["change"] == "down" and rise and not fall)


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


def check_claim(claim: dict, number: int, article_kind: str, source: str, published_day: str | None) -> dict:
    """The claim with `verdict` (accepted / flagged / rejected), `reasons`, `quote_start` and a checked `happened_on`.
    Entity reasons are added by the caller (entities.py) through `finish`."""
    reasons = []
    if claim.get("problem"):
        reasons.append(claim["problem"])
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
    if change_disagrees(claim):
        reasons.append("change_word_mismatch")
    return {**claim, "quote": quote or None, "quote_start": start, "happened_on": day, "reasons": reasons}


def finish(claim: dict) -> dict:
    """The verdict, once every reason is in."""
    reasons = claim["reasons"]
    claim["verdict"] = "rejected" if REJECT & set(reasons) else "flagged" if reasons else "accepted"
    return claim
