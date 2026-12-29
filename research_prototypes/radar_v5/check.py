"""What code can check of a record against its post, without a model and without a label. An empty field is never a finding.

A finding means "look at this", not "wrong": a word in an unusual form can also raise one."""

from __future__ import annotations

import re
import unicodedata

from research_prototypes.radar_v5 import metrics
from shared.bulletin import check as figures
from shared.radar import aliases

BLOCKING = ("evidence", "numbers", "companies", "stated_cause")     # what `gate` holds a record back for; none needs a list of names
DATE = re.compile(r"\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?")


def plain(text: str) -> str:
    """One spelling of quotes, spaces and case, so that a copied passage is found."""
    text = unicodedata.normalize("NFKC", text or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return " ".join(aliases.lower_tr(text).split())


def is_in(words: str | None, text: str, whole: bool = False) -> bool:
    """Does the text have these words, from the start of a word on? `whole`: the last word must not be cut either (a quotation);
    otherwise it may carry an ending ("bakır" in "bakırda")."""
    return bool(plain(words)) and bool(re.search(rf"(?<!\w){re.escape(plain(words))}{r'(?!\w)' if whole else ''}", plain(text)))


def findings(record: dict, post: dict) -> list[str]:
    text = f"{post['title']}\n{post['text']}"
    evidence = "\n".join(record["evidence"])
    out = [] if record["evidence"] else ["evidence: none given"]
    out += [f"evidence: not in the post: {q[:60]!r}" for q in record["evidence"] if not is_in(q, text, whole=True)]
    source, compared = record["source"] or {}, record["compared"] or {}
    said = [("companies", c["mention"]) for c in record["companies"]] + [("commodities", c["mention"]) for c in record["commodities"]]
    said += [("facility", record["facility"]), ("market", record["market"]), ("stated_cause", record["stated_cause"]),
             ("compared", compared.get("words")), *(("source", source.get(k)) for k in ("name", "person", "via"))]
    out += [f"{field}: not in the post: {words!r}" for field, words in said if words is not None and not is_in(words, text)]
    for c in record["commodities"]:
        known, _ = aliases.group("commodity", c["name"])
        if known and not aliases.mentions("commodity", c["name"], aliases.words(c["mention"])):
            out.append(f"commodities: {c['mention']!r} is not known as {known}")
    out += [f"places: {p!r} was not found in the post" for p in record["places"] if not aliases.mentions("region", p, aliases.words(text))]
    for n in record["numbers"]:
        if missing := figures.missing_in_sources(f"{n['value']} {n['unit'] or ''}", [evidence]):
            out.append(f"numbers: {missing[0]} is not in the evidence")
    out += [f"{f}: {record[f]!r} is not a date" for f in ("start_date", "end_date") if record[f] and not DATE.fullmatch(record[f])]
    if not metrics.fits(record["metric"], record["category"]):
        out.append(f"metric: {record['metric']} does not belong to {record['category']}")
    if named := metrics.contradicted(record["metric"], evidence):
        out.append(f"metric: {record['metric']}, but the evidence speaks of {named}")
    return out


def gate(record: dict, post: dict) -> list[str]:
    """Why a record must not go on to another agent; [] = it may. It is held, never deleted, and a held record still counts in the
    model's own quality. The gate sees only what is not in the post: a cause or a company of the same post in the wrong record, or a
    plan recorded as done, passes it."""
    return [f for f in findings(record, post) if f.partition(":")[0] in BLOCKING]
