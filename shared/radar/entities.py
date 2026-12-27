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
from shared.radar.extract import CHAINS, MACRO, THEMES

LISTS = {"theme": THEMES, "macro": MACRO, "chain": CHAINS}


def _word_in(alias: str, slug_text: str) -> bool:
    """Does a word of the text start with the alias? Turkish adds endings ("bakır" is found in "bakırda")."""
    wanted = slugify(alias)
    return bool(wanted) and f"-{wanted}" in slug_text


class Resolver:
    """One per run: the confirmed tags are read once and SEC's list is loaded at most once."""

    def __init__(self, conn, seclist: SecList | None = None):
        self.tags = {name: {"kind": kind, "maps_to": maps_to, "exchange": exchange, "us_listed": us, "source": source}
                     for name, kind, maps_to, exchange, us, source in conn.execute(
                         "SELECT tag, kind, maps_to, exchange, us_listed, source FROM tags WHERE status = 'confirmed'")}
        self.seclist = seclist or SecList()

    def _aliases(self, kind: str, key: str) -> set[str]:
        return {key} | {name for name, tag in self.tags.items() if tag["kind"] == kind and (tag["maps_to"] or name).lower() == key.lower()}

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

    def resolve(self, subject: dict, title: str | None, text: str, article_tags: list[str]) -> tuple[dict | None, bool]:
        """(the subject with `key`, `slug`, `verified_by`, `counted`, or None when it is dropped; is something doubtful?)."""
        kind, name = subject["type"], subject["name"]
        out = {**subject, "slug": slugify(name), "verified_by": "none", "counted": True}
        if kind == "company":
            if not named_in(name, title, text):
                return None, True               # a company the post does not name: dropped
            out["key"], out["verified_by"] = self._company(name)
            return out, False
        if kind in LISTS:
            wanted = slugify(name).replace("-", "_")
            out["key"], out["counted"] = f"{kind}:{wanted}", wanted in LISTS[kind]     # outside the list: kept, not counted
            return out, False
        if kind == "commodity":
            tag = self.tags.get(name)
            canonical = (tag["maps_to"] if tag and tag["kind"] == "commodity" and tag["maps_to"] else name).strip().lower()
            out["key"] = f"commodity:{canonical}"
        else:
            canonical = name
            out["key"] = f"{kind}:{slugify(name)}"
        aliases = self._aliases(kind, canonical)
        body = f"-{slugify(f'{title or str()} {text}')}-"
        named = any(_word_in(alias, body) for alias in aliases) or bool(aliases & set(article_tags))
        return out, not named
