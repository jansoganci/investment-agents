"""The audit: every recorded thing is judged against its post, not against somebody else's records. Definitions fixed before the
test: docs/RADAR_V5.md, "The audit". Nothing here asks a model.

A reader gives two answers, without being told what the gate held back:

    a record        `errors`: the critical errors in it, [] = none. A wrong number or unit is named by its place in the record: "number 2"
    a development   `recorded_by`: the numbers of the records that state it, [] = none. The important developments of each post are
                    written down before any answer exists

Every rate is right / of, and `of` counts only what is there: a record without a company is in no company rate. Numbers and units are
counted one by one; every other rate counts records, and one wrong number makes its whole record wrong in the precision. Leaving something out
is never an error of a record; it shows in the coverage. The rates stand twice, for all records and for those the gate let
through, and the coverage has the same `of` both times. A target is reached only when both sides reach it: holding records back
can never turn a missed target into a reached one."""

from __future__ import annotations

from research_prototypes.radar_v5 import check

# critical error → the fields one of which must be filled for it to be possible; () = always possible
CRITICAL = {"company": ("companies",), "commodity": ("commodities",), "measure": ("metric", "movement"), "number": ("numbers",),
            "unit": ("numbers",), "cause": ("stated_cause",), "date": ("start_date", "end_date"), "status": (), "unsupported": ()}
ONE_BY_ONE = ("number", "unit")
AT_LEAST = {"technical": 0.99, "precision": 0.90, "coverage": 0.85, "number": 0.98, "unit": 0.98, "company": 0.95, "commodity": 0.95,
            "status": 0.95}
AT_MOST = {"unsupported": 0.02}


class AuditError(ValueError):
    """Developments or verdicts that cannot be used; the message says where."""


def _places(kind: str, record: dict) -> list[str]:
    """What can be wrong one by one: "number 1", "number 2"…; a unit only where a unit or a currency is recorded."""
    return [f"{kind} {n}" for n, x in enumerate(record["numbers"], 1) if kind == "number" or x.get("unit") or x.get("currency")]


def _possible(error: str, record: dict) -> bool:
    return not CRITICAL[error] or any(record[f] for f in CRITICAL[error])


def check_developments(developments: dict, posts: dict) -> None:
    """article id → [{"what", "evidence": [passages]}]; [] = the post has no important one, None = not written yet."""
    if missing := sorted(i for i in posts if developments.get(i) is None):
        raise AuditError(f"important developments not written yet: {missing}")
    if strange := sorted(set(developments) - set(posts)):
        raise AuditError(f"no such post: {strange}")
    for article, items in developments.items():
        text = f"{posts[article]['title']}\n{posts[article]['text']}"
        for n, d in enumerate(items, 1):
            where = f"post {article}, development {n}"
            if not isinstance(d, dict) or set(d) != {"what", "evidence"} or not d["what"] or not d["evidence"] or not isinstance(d["evidence"], list):
                raise AuditError(f"{where}: needs `what` and `evidence`, a list of passages")
            if not all(check.is_in(q, text, whole=True) for q in d["evidence"]):
                raise AuditError(f"{where}: its evidence is not in the post word for word")


def form(answers: dict, developments: dict, old: dict | None = None) -> dict:
    """The empty verdicts of every answered post. What `old` already holds is kept: an answered post is never asked again."""
    return {str(i): (old or {}).get(str(i)) or {
        "records": [{"record": n, "what": r["what"], "errors": None} for n, r in enumerate(records, 1)],
        "developments": [{"what": d["what"], "recorded_by": None} for d in developments.get(i) or ()]} for i, records in answers.items()}


def check_verdicts(verdicts: dict, answers: dict, developments: dict) -> None:
    for i, records in answers.items():
        got = verdicts.get(str(i)) or {"records": [], "developments": []}
        if [v["record"] for v in got["records"]] != list(range(1, len(records) + 1)):
            raise AuditError(f"post {i}: the verdicts do not belong to these records")
        if [d["what"] for d in got["developments"]] != [d["what"] for d in developments.get(i) or ()]:
            raise AuditError(f"post {i}: the developments are not those of the verdicts")
        for v, r in zip(got["records"], records):
            where = f"post {i}, record {v['record']}"
            if not isinstance(v["errors"], list):
                raise AuditError(f"{where}: not judged yet")
            for e in v["errors"]:
                if (kind := str(e).partition(" ")[0]) in ONE_BY_ONE:
                    if e not in (places := _places(kind, r)):
                        raise AuditError(f"{where}: {e!r} does not say which one; possible here: {', '.join(places) or 'none, nothing is recorded'}")
                    continue
                if e not in CRITICAL:
                    raise AuditError(f"{where}: {e!r} is not a critical error; choose from {', '.join(CRITICAL)}")
                if not _possible(e, r):
                    raise AuditError(f"{where}: {e!r}, but nothing of the kind is recorded. Leaving out is not an error of a record")
        for n, d in enumerate(got["developments"], 1):
            if not isinstance(d["recorded_by"], list):
                raise AuditError(f"post {i}, development {n}: not judged yet")
            if not set(d["recorded_by"]) <= set(range(1, len(records) + 1)):
                raise AuditError(f"post {i}, development {n}: no such record")


def held(answers: dict, posts: dict) -> list[dict]:
    """Every record the gate holds back, whole and with its reasons."""
    return [{"article": i, "record": n, "reasons": why, "content": r} for i, records in sorted(answers.items())
            for n, r in enumerate(records, 1) if (why := check.gate(r, posts[i]))]


def _rates(rows: list[tuple], wanted: list[tuple]) -> dict:
    """name → (right, of). `rows`: (article, number, record, errors). `wanted`: (article, the numbers of the records that state it)."""
    out = {"precision": (sum(not e for *_, e in rows), len(rows))}
    for error in CRITICAL:
        if error in ONE_BY_ONE:
            told = [place in e for _, _, r, e in rows for place in _places(error, r)]
            out[error] = (told.count(False), len(told))
        elif error != "unsupported":
            told = [e for _, _, r, e in rows if _possible(error, r)]
            out[error] = (sum(error not in e for e in told), len(told))
    # a cause the post does not give is something the post does not say
    out["unsupported"] = (sum(bool({"unsupported", "cause"} & set(e)) for *_, e in rows), len(rows))
    clean = {(i, n) for i, n, _, e in rows if not e}       # a development stated only by a wrong record is not covered
    out["coverage"] = (sum(any((i, n) in clean for n in by) for i, by in wanted), len(wanted))
    return out


def measure(answers: dict, broken: dict, posts: dict, developments: dict, verdicts: dict) -> dict:
    """answers, broken: as request.read gives them. Developments of a post without a usable answer count as not covered."""
    check_verdicts(verdicts, answers, developments)
    back = {(h["article"], h["record"]) for h in held(answers, posts)}
    rows = [(i, v["record"], r, v["errors"]) for i, records in sorted(answers.items()) for v, r in zip(verdicts[str(i)]["records"], records)]
    wanted = [(i, d["recorded_by"]) for i in answers for d in verdicts[str(i)]["developments"]]
    wanted += [(i, []) for i in broken for _ in developments.get(i) or ()]
    technical = {"technical": (len(answers), len(answers) + len(broken))}
    passed = [row for row in rows if row[:2] not in back]
    stopped = [row for row in rows if row[:2] in back]
    return {"before": {**technical, **_rates(rows, wanted)}, "after": {**technical, **_rates(passed, wanted)},
            "gate": {"records": len(rows), "held": len(stopped), "held_right": sum(bool(e) for *_, e in stopped),
                     "held_wrongly": sum(not e for *_, e in stopped), "errors_let_through": sum(bool(e) for *_, e in passed)}}


def reached(name: str, result: dict) -> bool | None:
    """None: the rate has no target, or nothing was there to measure on one of the sides."""
    sides = [result[side][name] for side in ("before", "after")]
    if name not in {**AT_LEAST, **AT_MOST} or not all(of for _, of in sides):
        return None
    return all(right / of >= AT_LEAST[name] if name in AT_LEAST else right / of <= AT_MOST[name] for right, of in sides)


def text(result: dict) -> str:
    """The report for a person: counts beside every rate, because a few records move it by several points."""
    show = lambda pair: f"{pair[0]}/{pair[1]} {pair[0] / pair[1]:.1%}" if pair[1] else "-"         # noqa: E731
    order = [*AT_LEAST, *AT_MOST, *(n for n in result["before"] if n not in {**AT_LEAST, **AT_MOST})]
    lines = [f"{'Judged against the post':24}{'before the gate':>18}{'after the gate':>18}{'target':>9}"]
    for name in order:
        target = f"≥ {AT_LEAST[name]:.0%}" if name in AT_LEAST else f"≤ {AT_MOST[name]:.0%}" if name in AT_MOST else ""
        said = {True: "reached", False: "NOT reached", None: "not measured" if target else ""}[reached(name, result)]
        lines.append(f"{name:24}{show(result['before'][name]):>18}{show(result['after'][name]):>18}{target:>9}  {said}".rstrip())
    g = result["gate"]
    return "\n".join([*lines, f"Gate: {g['held']} of {g['records']} records held back, {g['held_right']} with a critical error and "
                              f"{g['held_wrongly']} without; {g['errors_let_through']} records with a critical error passed it"])
