"""Entity names I have decided about, and the few that wait for me. No model, nothing is sent anywhere.

The policy (DECISIONS.md, 2026-12-28): an unambiguous name with evidence resolves by itself; a decision of mine is reused; an
unknown name is kept, never forced into a list; only a name that is ambiguous AND would change a counted signal is put on the
review list; companies, tickers and subsidiaries are never merged on closeness. Claims are append-only, so a decision is a new
row in `radar_mappings` and is applied when claims are read: the newest one wins, `reset` takes it back."""

from __future__ import annotations

from agents.eye.extract import slugify
from shared import clock
from shared.radar import mention
from shared.radar.evidence import supported

KINDS = ("commodity", "company", "region", "sector")
# code cannot tell which identity these are
AMBIGUOUS = ("similar_company", "longer_name", "mention_unverified", "similar_asset", "facility_in_name")
_PRESSURE_EFFECTS = ("supply_up", "supply_down", "demand_up", "demand_down", "inventory_up", "inventory_down")


def decisions(conn) -> dict[tuple[str, str], tuple[str, str | None]]:
    """(kind, name slug) → (decision, target key), the newest of each."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'radar_mappings'").fetchone():
        return {}                                               # a database before step 25, read by the replay
    out: dict = {}
    for kind, name, decision, target in conn.execute("SELECT kind, name, decision, target_key FROM radar_mappings ORDER BY id"):
        if decision == "reset":
            out.pop((kind, name), None)
        else:
            out[(kind, name)] = (decision, target)
    return out


def label(subject: dict) -> str:
    """What a decision is about: the name. Where the words written are not the name the model gave, the pair of the two, so
    that deciding about a subsidiary never decides about its parent."""
    if subject.get("pending") == "longer_name":
        return f"{subject.get('written')} = {subject.get('name')}"
    if subject.get("pending") == "mention_unverified":
        return f"{mention.without_endings(subject.get('mention') or '')} = {subject.get('name')}"
    return subject.get("name") or ""


def apply(subjects: list[dict], decided: dict) -> list[dict]:
    """The subjects as my decisions make them. Evidence is not touched: a decision says what a name is, never that a claim
    supports it."""
    out = []
    for subject in subjects:
        found = decided.get((subject["type"], slugify(label(subject)))) if decided else None
        if found is None:
            out.append(subject)
            continue
        decision, target = found
        subject = {k: v for k, v in subject.items() if k != "pending"}
        subject["mapped"] = decision
        if decision == "same":
            subject.update(key=target, counted=True)
        elif decision == "new":
            subject.update(key=subject["key"].replace(":unlisted:", ":"), counted=True)
        else:
            subject["counted"] = False
        out.append(subject)
    return out


def record(conn, kind: str, name: str, decision: str, target: str | None = None, note: str | None = None,
           stamp: str | None = None) -> None:
    """Keep a decision of mine. Raises ValueError when it says nothing usable."""
    if kind not in KINDS or not slugify(name):
        raise ValueError(f"the kind is one of {', '.join(KINDS)} and the name is not empty")
    if decision == "same" and not (target or "").startswith(f"{kind}:"):
        raise ValueError(f"--same takes a key of that kind, as {kind}:…")
    if decision != "same":
        target = None
    with conn:
        conn.execute("INSERT INTO radar_mappings (kind, name, decision, target_key, note, decided_by, created_at) "
                     "VALUES (?, ?, ?, ?, ?, 'user', ?)", (kind, slugify(name), decision, target, note, stamp or clock.utc_iso()))


def matters(claim: dict, subject: dict) -> bool:
    """Would this claim give a counted signal if the name were settled? That is what "economically significant" means here."""
    return (claim["verdict"] != "rejected" and claim["attribution"] == "fact" and claim["state"] == "happened"
            and claim.get("reading") != "inferred" and supported(subject, claim.get("reasons"))
            and subject.get("affects") in (None, "own") and not (claim.get("product") and subject["type"] == "commodity")
            and subject.get("role") in ("subject", "direct")
            and (claim["kind"] == "driver" and claim["effect"] in _PRESSURE_EFFECTS
                 or bool(claim["metric"]) and claim["metric"] != "capacity" and claim["change"] in ("up", "down")))


def pending(claims: list[dict]) -> list[dict]:
    """[{kind, name, why, claims, articles, significant, ambiguous, similar, mentions}] over these claims (decisions already
    applied), those for me first."""
    found: dict = {}
    for claim in claims:
        for subject in claim["subjects"]:
            why = subject.get("pending")
            if not why:
                continue
            item = found.setdefault((subject["type"], slugify(label(subject))), {
                "kind": subject["type"], "name": label(subject), "why": why, "claims": [], "articles": set(),
                "significant": False, "similar": set(), "mentions": set()})
            item["claims"].append(claim["id"])
            item["articles"].add(claim["article_id"])
            item["significant"] = item["significant"] or matters(claim, subject)
            item["similar"].update(subject.get("similar") or ())
            item["mentions"].update([subject["mention"]] if subject.get("mention") else [])
            if why in AMBIGUOUS:
                item["why"] = why
    for item in found.values():
        item["ambiguous"] = item["why"] in AMBIGUOUS
        item["escalate"] = item["ambiguous"] and item["significant"]
    return sorted(found.values(), key=lambda i: (not i["escalate"], -len(i["articles"]), i["kind"], i["name"]))


def review_lines(items: list[dict], everything: bool = False) -> list[str]:
    """The periodic review list: what I have to decide, and how many names only wait."""
    mine = [i for i in items if i["escalate"]]
    rest = [i for i in items if not i["escalate"]]
    lines = [f"To decide: {len(mine)}."]

    def show(item):
        about = f" · close to {', '.join(sorted(item['similar']))}" if item["similar"] else ""
        said = f" · written {', '.join(sorted(item['mentions']))}" if item["mentions"] else ""
        return (f"  {item['kind']} \"{item['name']}\" ({item['why']}) · {len(item['claims'])} claim(s) in "
                f"{len(item['articles'])} article(s){said}{about}")

    lines += [show(item) for item in mine]
    if mine:
        lines.append("  Decide with: enrich-map --kind KIND --name \"NAME\" --same KEY | --new | --ignore")
    lines.append(f"Waiting, not for you to decide: {len(rest)} (unknown names, or nothing they would change).")
    if everything:
        lines += [show(item) for item in rest]
    return lines
