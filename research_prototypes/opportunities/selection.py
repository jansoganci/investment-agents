"""Research now · watch · archive. Gates with named reasons; at most five researched, and no quota: zero is a normal week.

The cap only ranks among developments that already passed every gate, by a fixed order written here, not by a score."""

from __future__ import annotations

from research_prototypes.opportunities.world import day

RESEARCH, WATCH, ARCHIVE = "research_now", "watch", "archive"
_DURATION = {"structural": 0, "temporary": 1, "unknown": 2}
_MOVE = {"little_move": 0, "some_move": 1, "unknown": 2, "large_move": 3}


def novelty(evidence: list, previous: dict | None) -> str:
    """Only something that happened or was decided reopens a development: another forecast or rumour about it does not."""
    if previous is None:
        return "new"
    fresh = [e for e in evidence if e["id"] not in previous["evidence_ids"] and e["status"] in ("confirmed", "planned")]
    return "updated" if fresh else "repeat"


def already_researched(evidence: list, previous: dict | None) -> bool:
    """Researched in some earlier week, and nothing that happened or was decided has arrived since that research."""
    done = (previous or {}).get("researched")
    return bool(done) and novelty(evidence, done) == "repeat"


def classify(a: dict, previous: dict | None, as_of: str, rules: dict) -> tuple[str, list]:
    """(bucket, reasons). `a` is one assessment of the pipeline; a reason is {code, …its data}."""
    answers, verdict = a["answers"], a["challenge"]["verdict"]
    changed = answers["changed"].value
    newest = max(e["published_at"] for e in a["evidence"])
    age = (day(as_of) - day(newest)).days
    drop = []
    if changed == "no":
        drop.append({"code": "no_change", "statuses": answers["changed"].data["statuses"]})
    if answers["material"].value == "no":
        drop.append({"code": "not_material", "share": a["share"]})
    if verdict == "broken":
        drop.append({"code": "invalidated"})
    if age > rules["stale_days"]:
        drop.append({"code": "stale", "days": age})
    if drop:
        return ARCHIVE, drop

    wait = []
    if changed == "forecast_only":
        wait.append({"code": "forecast_only"})
    if changed == "announced" and not rules["announced_primary_can_be_researched"]:
        wait.append({"code": "announced_only"})
    if answers["material"].value == "unknown":
        wait.append({"code": "materiality_unknown", "why": answers["material"].code})
    if answers["testable"].value != "yes":
        wait.append({"code": "not_testable"})
    if not a["targets"]:
        wait.append({"code": "no_company"})
    elif not any(t.documented for t in a["targets"]):
        wait.append({"code": "no_documented_path"})
    if answers["priced_in"].value == "large_move":
        wait.append({"code": "large_price_move", **{k: answers["priced_in"].data[k] for k in ("symbol", "move", "benchmark")}})
    if already_researched(a["evidence"], previous):
        wait.append({"code": "already_researched", "on": previous["researched"]["as_of"]})
    if wait:
        return WATCH, wait
    return RESEARCH, [{"code": "passed", "weakened": verdict == "weakened"}]


def order(a: dict) -> tuple:
    """The tie-break when more than the cap pass: happened before announced, longer before shorter, less moved before more
    moved, larger share first, newer first; the id last so the same input always gives the same list."""
    answers = a["answers"]
    newest = max(e["published_at"] for e in a["evidence"])
    duration = answers["duration"]
    rank = _DURATION[duration.value]
    if duration.value == "structural" and duration.data["status"] == "forecast":
        rank = _DURATION["temporary"]                  # "it will last", said by a forecast, does not move it up
    return (answers["changed"].value != "yes", rank, _MOVE[answers["priced_in"].value],
            -(a["share"] or 0), -day(newest).toordinal(), a["id"])


def select(assessments: list, previous: dict, as_of: str, rules: dict) -> dict[str, list]:
    buckets: dict = {RESEARCH: [], WATCH: [], ARCHIVE: []}
    for a in assessments:
        bucket, reasons = classify(a, previous.get(a["id"]), as_of, rules)
        a["bucket"], a["reasons"] = bucket, reasons
        buckets[bucket].append(a)
    ranked = sorted(buckets[RESEARCH], key=order)
    cap = rules["max_research_now"]
    for a in ranked[cap:]:
        a["bucket"], a["reasons"] = WATCH, [{"code": "over_cap", "cap": cap}]
        buckets[WATCH].append(a)
    buckets[RESEARCH] = ranked[:cap]
    for name in (WATCH, ARCHIVE):
        buckets[name].sort(key=lambda a: a["id"])
    return buckets
