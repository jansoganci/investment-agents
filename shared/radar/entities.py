"""Who or what a claim is about, as a stable key worked out in code from my confirmed tags and SEC's company list. A model's
ticker is never used (none is asked), and a bare symbol is never an identity ("AAL" is Anglo American in the Radar data and
American Airlines in the US).

    commodity:copper · company:sec:<CIK> · company:<EXCHANGE>:<SYMBOL> · company:us:<TICKER> (SEC not reachable)
    company:name:<slug> · region:<slug> · sector:<slug> · theme:<name> · macro:<name> · chain:<name>"""

from __future__ import annotations

from agents.eye.companies import named_in
from agents.eye.extract import slugify
from agents.eye.tags import SecList, names_close
from shared import config, sec
from shared.radar import aliases, checks, evidence
from shared.radar.extract import CHAINS, MACRO, THEMES

LISTS = {"theme": THEMES, "macro": MACRO, "chain": CHAINS}


class Resolver:
    """One per run: the confirmed tags are read once and SEC's list is loaded at most once."""

    def __init__(self, conn, seclist: SecList | None = None):
        self.tags = {name: {"kind": kind, "maps_to": maps_to, "exchange": exchange, "us_listed": us, "source": source}
                     for name, kind, maps_to, exchange, us, source in conn.execute(
                         "SELECT tag, kind, maps_to, exchange, us_listed, source FROM tags WHERE status = 'confirmed'")}
        self.seclist = seclist or SecList()

    def _canonical(self, kind: str, name: str) -> tuple[str, set[str]]:
        """(the name the key is made of, the confirmed tags that stand for it). Synonyms ("oil", "crude oil") give one key:
        the one my tags already use, else the table's."""
        tag = self.tags.get(name)
        if tag and tag["kind"] == kind == "commodity" and tag["maps_to"]:
            name = tag["maps_to"]
        canonical, same = aliases.group(kind, name)
        mine = {t: row["maps_to"] or t for t, row in self.tags.items()
                if row["kind"] == kind and (row["maps_to"] or t).lower() in same}
        if kind == "commodity":
            used = sorted({value.lower() for value in mine.values()})
            chosen = canonical if not used or canonical in used else used[0]
            return (chosen or name).strip().lower(), set(mine)
        return canonical or name, set(mine)

    def _company_tag(self, name: str):
        companies = [(n, t) for n, t in self.tags.items() if t["kind"] == "company"]
        for n, tag in companies:
            if slugify(n) == slugify(name):
                return n, tag
        for n, tag in companies:
            if names_close(n, name):
                return n, tag
        return None, None

    def _company(self, name: str) -> tuple[str, str]:
        _, tag = self._company_tag(name)
        fallback = (f"company:name:{slugify(name)}", "none")
        if tag is None:
            return fallback
        symbol = (tag["maps_to"] or "").strip().upper()
        by_me = "user" if tag["source"] == "user" else "none"
        if tag["us_listed"] == 1 and symbol:
            try:
                found = self.seclist.find(symbol)
            except (sec.SecError, config.SettingMissing):
                return f"company:us:{symbol}", "none"
            return (f"company:sec:{found['cik']}", "sec") if found else (f"company:us:{symbol}", by_me)
        if tag["us_listed"] == 0 and symbol and tag["exchange"]:
            return f"company:{slugify(tag['exchange']).upper()}:{symbol}", by_me
        return fallback

    def _finder(self, kind: str, name: str, mine: set[str]):
        """A function text → the canonical names of this kind that it mentions: the table's, my tags' and this one."""
        known: dict[str, set[str]] = {canonical: set() for canonical in aliases.TABLES[kind]}
        for tag, row in self.tags.items():
            if row["kind"] == kind:
                value = row["maps_to"] or tag
                known.setdefault(aliases.group(kind, value)[0] or value.lower(), set()).add(tag)
        known.setdefault(name, set()).update(mine)

        def find(text: str) -> set[str]:
            found = aliases.words(text)
            return {canonical for canonical, tags in known.items() if aliases.mentions(kind, canonical, found, tags)}
        return find

    def _companies(self, others: list[str], name: str):
        """A function text → which of the known companies it mentions (`name` stands for itself and its close spellings)."""
        known = {n for n, tag in self.tags.items() if tag["kind"] == "company"} | set(others) | {name}

        def find(text: str) -> set[str]:
            return {name if names_close(n, name) else n for n in known if named_in(n, None, text)}
        return find

    @staticmethod
    def _elsewhere(claim: dict) -> str | None:
        """A passage that is not in the post is rejected for that alone: there is no place to be near."""
        return "entity_not_local" if claim.get("quote_start", -1) >= 0 else None

    def resolve(self, subject: dict, title: str | None, text: str, article_tags: list[str], claim: dict | None = None,
                companies: list[str] = ()) -> tuple[dict | None, str | None]:
        """(the subject with `key`, `slug`, `verified_by`, `counted`, `evidence`, or None when it is dropped; the reason the
        claim is flagged, or None). `claim` = its checked passage (without one, the whole text counts as the passage);
        `companies` = the other company names of the same answer."""
        kind, name = subject["type"], subject["name"]
        out = {**subject, "slug": slugify(name), "verified_by": "none", "counted": True}
        claim = claim or {"quote": checks.plain(text), "quote_start": 0}
        quote = claim.get("quote") or ""
        where = dict(levels=evidence.around(text, claim.get("quote_start", -1), len(quote)), title=title or "",
                     tags=". ".join(article_tags), text=text)
        if kind == "company":
            if not named_in(name, title, text):
                return None, "company_not_named"               # a company the post does not name: dropped
            out["key"], out["verified_by"] = self._company(name)
            out["evidence"] = evidence.support(name, claim, self._companies(companies, name), **where)
            return out, None if out["evidence"] else self._elsewhere(claim)
        if kind in LISTS:
            wanted = slugify(name).replace("-", "_")
            out["key"], out["counted"] = f"{kind}:{wanted}", wanted in LISTS[kind]     # outside the list: kept, not counted
            return out, None
        canonical, mine = self._canonical(kind, name)
        out["key"] = f"commodity:{canonical}" if kind == "commodity" else f"{kind}:{slugify(canonical)}"
        known_as = aliases.group(kind, canonical)[0] or canonical.lower()
        out["evidence"] = evidence.support(known_as, claim, self._finder(kind, known_as, mine), **where)
        if out["evidence"]:
            return out, None
        anywhere = self._finder(kind, known_as, mine)(f"{title or ''}. {text}. {'. '.join(article_tags)}")
        if known_as not in anywhere:
            return out, "entity_not_named"
        return out, self._elsewhere(claim)
