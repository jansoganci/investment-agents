"""The measured trial of the v5 record on real posts. Only `run --pay` costs money.

    uv run python -m research_prototypes.radar_v5.trial pick   DIR [--count 10] [--ids 1,2] [--skip OLDER_DIR]
    uv run python -m research_prototypes.radar_v5.trial sheet  DIR            posts and labels side by side, for a person (sheet.md)
    uv run python -m research_prototypes.radar_v5.trial run    DIR            free: what would be asked, and its worst case
    uv run python -m research_prototypes.radar_v5.trial run    DIR --pay [--calls 1] [--way five]        one post a call unless told otherwise
    uv run python -m research_prototypes.radar_v5.trial audit  DIR            the form for judging every record against its post
    uv run python -m research_prototypes.radar_v5.trial report DIR            the automatic score, the gate and the audit (report.txt, details.txt, held.json)

DIR holds whole posts, so it must be outside the repository. The system's database is opened read-only and never written.

Nothing is asked before every post has its labels (labels.json) and its important developments (developments.json): what is written
after reading an answer measures nothing. A stopped trial goes on
where it stopped, and no post is paid twice. One call may cost at most $0.30 and one folder at most $0.60, both in the worst case;
nothing raises these. Spend is kept in the same record as the earlier trials (~/radar-trials/spend.jsonl), and the monthly AI limit
counts both. No fallback model and no automatic second try. docs/RADAR_V5_TRIAL.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import uuid
from pathlib import Path

import openai

from research_prototypes.radar import deepseek_trial as guards
from research_prototypes.radar.deepseek_trial import Refused
from research_prototypes.radar_v5 import audit as audits
from research_prototypes.radar_v5 import request, schema, score
from research_prototypes.radar_v5.__main__ import answers
from shared import ai, clock, config, redact
from shared.radar import budget
from shared.radar import executor as executors

FOLDER_USD = 0.60                  # the most one folder may cost, worst case of the next call included
COUNT = 10
SHORTEST, LONGEST = 300, 12_000    # characters of a picked post: a longer one is hard to label completely
NEWEST = 400                       # how many of the newest posts are looked at for a mix
BAD_IN_A_ROW = 3                   # unusable calls after which the trial stops by itself; the very first one stops it at once
WAYS = {"one": 1, "five": 5}
A_MONTH = 3_000                    # posts: 100 a day
KINDS = {                          # only to get a mix of posts; the model never sees this
    "view": r"hedef fiyat|target price|analist|analyst|tavsiye|rating",
    "results": r"bilanço|net k[âa]r|\bciro\b|çeyre[kğ]|quarter|earnings|revenue",
    "policy": r"\bvergi|\bkota|tarife|yasak|yaptırım|tariff|quota|\bban\b|sanction",
    "supply": r"üretim|\bmaden|grev\b|kapasite|\bstok|production|\bmine\b|strike|inventor",
}


# --- the folder -------------------------------------------------------------------------------------------------------------

def _load(path: Path, empty=None):
    if not path.exists() and empty is not None:
        return empty
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Refused(f"{path} cannot be read ({type(error).__name__})") from None


def _save(path: Path, data) -> None:
    """Whole or not at all: a stopped run never leaves half a file."""
    new = path.with_suffix(".new")
    new.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    new.replace(path)


class Folder:
    def __init__(self, path: Path):
        self.path = path.expanduser().resolve()
        guards.outside(self.path)

    def posts(self) -> list[dict]:
        return _load(self.path / "posts.json")

    def labels(self) -> dict:
        """article id → records. Refused while one post has none: null = not labelled yet, [] = nothing to record in it."""
        try:
            labels = {int(k): v for k, v in _load(self.path / "labels.json").items()}
            posts = {p["id"]: p for p in self.posts()}
            if missing := sorted(i for i in posts if labels.get(i) is None):
                raise Refused(f"not labelled yet: {missing}. Label every post before a model is asked")
            score.check_labels(labels, posts)
        except (score.LabelError, AttributeError, TypeError, ValueError, KeyError) as error:
            raise Refused(f"labels.json: {error}") from None
        return labels

    def developments(self) -> dict:
        """article id → its important developments. Refused while one post has none written; {} = the folder is older than the audit."""
        if not (self.path / "developments.json").exists():
            return {}
        try:
            written = {int(k): v for k, v in _load(self.path / "developments.json").items()}
            audits.check_developments(written, {p["id"]: p for p in self.posts()})
        except (AttributeError, TypeError, ValueError) as error:
            raise Refused(f"developments.json: {error}") from None
        return written

    def digest(self, name: str = "labels") -> str | None:
        path = self.path / f"{name}.json"
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None

    def about(self) -> dict:
        return _load(self.path / "trial.json")

    def calls(self, way: str) -> list[dict]:
        return _load(self.path / f"{way}.json", empty=[])

    def left(self, way: str) -> list[list[dict]]:
        """The calls of this way that were not answered yet."""
        done = {tuple(c["asked"]) for c in self.calls(way)}
        return [some for some in request.batches(self.posts(), WAYS[way]) if tuple(p["id"] for p in some) not in done]


# --- pick -------------------------------------------------------------------------------------------------------------------

def _kind(title: str, text: str) -> str:
    words = f"{title}\n{text}".lower()
    return next((kind for kind, pattern in KINDS.items() if re.search(pattern, words)), "other")


def mix(rows: list[tuple], count: int) -> list[int]:
    """`rows` (id, title, text), newest first → ids: one of every kind in turn, so that ten posts are not ten price reports."""
    piles: dict = {}
    for i, title, text in rows:
        piles.setdefault(_kind(title or "", text), []).append(i)
    chosen: list = []
    while len(chosen) < count and any(piles.values()):
        chosen += [pile.pop(0) for pile in piles.values() if pile]
    return chosen[:count]


def pick(args) -> int:
    folder = Folder(args.folder)
    if (folder.path / "posts.json").exists():
        raise Refused(f"{folder.path} already holds a trial; choose a new folder")
    seen = {p["id"] for d in args.skip for p in Folder(d).posts()}
    source = guards.open_readonly((args.db or config.db_path()).expanduser())
    try:
        ids = args.ids
        if ids is None:
            rows = source.execute(
                "SELECT id, title, full_text FROM articles WHERE text_missing = 0 AND length(trim(coalesce(full_text, ''))) BETWEEN ? AND ? "
                "AND id NOT IN (SELECT article_id FROM radar_enrichments) ORDER BY created_at DESC, id DESC LIMIT ?",
                (SHORTEST, LONGEST, NEWEST)).fetchall()
            ids = mix([r for r in rows if r[0] not in seen], args.count)
        elif again := seen & set(ids):
            raise Refused(f"already in an older trial: {sorted(again)}")
        items = guards.choose(source, ids, sys.maxsize) if ids else []
    except sqlite3.Error as error:
        raise Refused(f"the posts could not be read: {error}") from None
    finally:
        source.close()
    if not items:
        raise Refused("no post was found")
    folder.path.mkdir(parents=True, exist_ok=True)
    _save(folder.path / "trial.json", {"trial": uuid.uuid4().hex[:12], "picked_at": clock.utc_iso(), "labels": None, "developments": None})
    for name in ("labels", "developments"):
        _save(folder.path / f"{name}.json", {str(i["id"]): None for i in items})
    _save(folder.path / "posts.json", [{"id": i["id"], "published_at": i["day"], "title": i["title"] or "", "text": i["source"]} for i in items])
    for i in items:
        print(f"  {i['id']} · {i['day'] or '-'} · {_kind(i['title'] or '', i['source'])} · {len(i['source']):,} characters · {(i['title'] or '')[:70]}")
    print(f"{len(items)} posts are in {folder.path}. Next: labels.json and developments.json. The folder holds whole posts: never put it into git.")
    return 0


# --- sheet ------------------------------------------------------------------------------------------------------------------

def _shown(value) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{k}: {v}" for k, v in value.items() if v not in (None, ""))
    return " · ".join(map(_shown, value)) if isinstance(value, list) else str(value)


def sheet(args) -> int:
    folder = Folder(args.folder)
    labels, important, out = _load(folder.path / "labels.json"), _load(folder.path / "developments.json", empty={}), []
    for p in folder.posts():
        out += [f"# {p['id']} · {p['published_at'] or '-'} · {p['title']}", "", p["text"], ""]
        records = labels.get(str(p["id"]))
        out += ["**Not labelled yet**" if records is None else "**Nothing to record**" if not records else f"**{len(records)} record(s)**", ""]
        for n, r in enumerate(records or (), 1):
            out += [f"{n}."] + [f"   - {field}: {_shown(value)}" for field, value in r.items() if value not in (None, "", [])] + [""]
        out += ["**Important developments**", ""] + [f"- {_shown(d)}" for d in important.get(str(p["id"])) or ["not written, or none"]] + [""]
        out += ["---", ""]
    (folder.path / "sheet.md").write_text("\n".join(out), encoding="utf-8")
    print(f"{folder.path / 'sheet.md'}: read each post, then check that its records say everything it says, and nothing more.")
    return 0


# --- run --------------------------------------------------------------------------------------------------------------------

def worst_case(body: dict) -> float:
    system = body["messages"][0]["content"] + json.dumps([body["tools"], body["tool_choice"]], ensure_ascii=False)
    return budget.worst_case(executors.JOB, system, body["messages"][1]["content"], body["max_tokens"], None)


def spent_here(ledger: guards.Ledger, trial: str) -> float:
    """Dollars of this folder's calls; one whose cost was never learnt counts as its worst case."""
    ledger.spent()                                         # an unreadable record is refused there
    found = {}
    for line in ledger.path.read_text(encoding="utf-8").splitlines() if ledger.path.exists() else ():
        row = json.loads(line)
        if row["trial"].startswith(f"{trial}-") and row["kind"] in ("reserved", "settled"):
            found[row["trial"]] = float(row["usd"])
    return sum(found.values())


def _ask(client, body: dict) -> tuple[dict, float]:
    began = time.monotonic()
    sent = dict(body)
    thinking = {"thinking": sent.pop("thinking")}          # not a name the client library knows
    try:
        got = client.chat.completions.create(**sent, extra_body=thinking)
    except openai.APIStatusError as error:
        raise RuntimeError(f"HTTP {error.status_code}: {redact.clean(str(error))[:300]}") from None
    except openai.APIConnectionError:
        raise RuntimeError("no answer (connection or time limit); it may still be billed") from None
    return got.model_dump(mode="json"), time.monotonic() - began


def run(args, make_client=openai.OpenAI, read=guards.balance) -> int:
    folder, ledger = Folder(args.folder), guards.Ledger(args.ledger)
    folder.labels()
    if not folder.developments():
        raise Refused("there is no developments.json: write the important developments of every post before a model is asked")
    about = folder.about()
    if about["labels"] and (about["labels"], about.get("developments")) != (folder.digest(), folder.digest("developments")):
        raise Refused("the labels or developments were changed after the first answer; a report can still be made, but no more calls")
    entry = ai.chain(executors.JOB)[0]
    if entry["provider"] != "deepseek":
        raise Refused(f"the first model of the '{executors.JOB}' job is {entry['provider']}'s, not DeepSeek's")
    plan = [(way, some, request.body(some, entry["model"])) for way in [args.way] for some in folder.left(way)]
    plan = plan[:args.calls]
    if not plan:
        print("Every call was already answered. Next: report.")
        return 0
    costs = [worst_case(body) for _, _, body in plan]
    for (way, some, body), cost in zip(plan, costs):
        print(f"  {way:4} · posts {', '.join(str(p['id']) for p in some)} · at most {body['max_tokens']:,} tokens back · worst case ${cost:.3f}")
    print(f"{len(plan)} call(s) to {entry['model']}, thinking off, strict mode. Worst case together ${sum(costs):.2f}; it stops at "
          f"${FOLDER_USD:.2f} for this folder. Spent here so far: ${spent_here(ledger, about['trial']):.4f}")
    if (most := max(costs)) > guards.MAX_USD:
        raise Refused(f"one call could cost ${most:.2f}, more than ${guards.MAX_USD:.2f}: take shorter posts")
    if not args.pay:
        print("Nothing was asked and nothing was paid. Add --pay to ask.")
        return 0
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        raise Refused("DEEPSEEK_API_KEY is not set")
    with ledger.alone():
        print(f"Balance before: {guards.money(read(key))}")
        client = make_client(api_key=key, base_url=request.BASE_URL, timeout=float(config.settings()["ai"]["timeout_s"]), max_retries=0)
        problem = _calls(folder, ledger, about, plan, costs, client, entry["model"])
        try:
            print(f"Balance after:  {guards.money(read(key))} (it can lag behind)")
        except Refused as error:
            print(f"Balance after:  {error}")
    print(f"Spent here: ${spent_here(ledger, about['trial']):.4f} (peak list price). Calls left: {len(folder.left(args.way))}")
    if problem:
        print(f"STOPPED: {problem}")
    return 1 if problem else 0


def _calls(folder: Folder, ledger, about: dict, plan: list, costs: list[float], client, model: str) -> str:
    """Ask them one after another. Returns what stopped it, or "". Every answer is on disk before the next call."""
    bad = 0
    for (way, some, body), most in zip(plan, costs):
        if spent_here(ledger, about["trial"]) + most > FOLDER_USD:
            return f"the next call could pass ${FOLDER_USD:.2f} for this folder"
        if most > guards.month_room(config.db_path()) - ledger.spent(clock.utc_iso()[:7]):
            return "the program's monthly AI limit has no room for the next call"
        asked, call = [p["id"] for p in some], f"{about['trial']}-{uuid.uuid4().hex[:8]}"
        first = not any(folder.calls(w) for w in WAYS)
        if first:                                          # from here on the labels are fixed
            about["labels"], about["developments"] = folder.digest(), folder.digest("developments")
            _save(folder.path / "trial.json", about)
        ledger.add(call, "reserved", most, model=model, articles=asked)
        try:
            raw, seconds = _ask(client, body)
        except RuntimeError as error:
            return f"{error}. The call is booked at its worst case; it was not repeated"
        used = guards.tokens(raw.get("usage") or {})
        cost = guards.list_price(used, model)
        _save(folder.path / f"{way}.json", [*folder.calls(way), {"asked": asked, "seconds": seconds, "tokens": used, "usd": cost,
                                                                  "worst_case_usd": most, "form": schema.FORM, "response": raw}])
        if cost is not None:
            ledger.add(call, "settled", cost, tokens=used)
        got = request.read(raw, asked)
        print(f"  {way:4} · {len(got.records)}/{len(asked)} usable · {sum(map(len, got.records.values()))} records · {seconds:.0f} s · "
              + (f"${cost:.4f}" if cost is not None else "cost not reported") + "".join(f" · {i}: {why}" for i, why in got.broken.items()), flush=True)
        if cost is not None and cost > most:
            return "the call cost more than its worst case: DeepSeek did not keep to the answer limit"
        if used.get("thinking"):
            return "thinking was turned off, but DeepSeek reports thinking tokens"
        bad = 0 if got.records else bad + 1
        if bad and (first or bad == BAD_IN_A_ROW):
            return "the first answer was not usable; look at it before paying for more" if first else f"{bad} calls in a row gave nothing usable"
    return ""


# --- audit ------------------------------------------------------------------------------------------------------------------

def audit(args) -> int:
    """The form a reader fills, and the posts and records to read. The gate is not mentioned: it must not lead the reader."""
    folder = Folder(args.folder)
    if not folder.calls(args.way):
        raise Refused("there is no answer yet")
    got, path = answers(folder.calls(args.way))["answers"], folder.path / f"audit_{args.way}.json"
    developments = folder.developments()
    _save(path, audits.form(got, developments, _load(path, empty={})))
    out = ["Critical errors: " + ", ".join(audits.CRITICAL) + ". A wrong number or unit with its place: \"number 2\", \"unit 1\". What each one means: docs/RADAR_V5.md, \"The audit\".", ""]
    for p in (p for p in folder.posts() if p["id"] in got):
        out += [f"# {p['id']} · {p['published_at'] or '-'} · {p['title']}", "", p["text"], ""]
        for n, r in enumerate(got[p["id"]], 1):
            out += [f"**Record {n}**"] + [f"- {field}: {_shown(value)}" for field, value in r.items()
                                               if field != "numbers" and value not in (None, "", [])]
            out += [f"- number {k}: {_shown(x)}" for k, x in enumerate(r["numbers"], 1)] + [""]
        out += ["**Important developments**", ""] + [f"{n}. {_shown(d)}" for n, d in enumerate(developments.get(p["id"]) or (), 1)] + ["", "---", ""]
    (folder.path / f"audit_{args.way}.md").write_text("\n".join(out), encoding="utf-8")
    print(f"Read {path.with_suffix('.md')} and fill {path}: `errors` of every record ([] = none), `recorded_by` of every development ([] = none).")
    return 0


def _audited(folder: Folder, way: str, kept: dict, posts: dict) -> str:
    verdicts = _load(folder.path / f"audit_{way}.json", empty={})
    if not verdicts:
        return "Judged against the post: not yet (command `audit`)"
    try:
        return audits.text(audits.measure(kept["answers"], kept["broken"], posts, folder.developments(), verdicts))
    except (audits.AuditError, KeyError, TypeError) as error:
        return f"Judged against the post: no rate. {error}"


# --- report -----------------------------------------------------------------------------------------------------------------

def usage(calls: list[dict]) -> str:
    """Time, tokens and money of one way; a call that did not report its cost counts at its worst case."""
    posts = sum(len(c["asked"]) for c in calls)
    total = lambda name: sum(c["tokens"].get(name) or 0 for c in calls)                          # noqa: E731
    usd = sum(c["usd"] if c["usd"] is not None else c["worst_case_usd"] for c in calls)
    return (f"Use           {len(calls)} call(s), {posts} posts · {sum(c['seconds'] for c in calls) / posts:.0f} s a post · input {total('input'):,} "
            f"(cached {total('cached'):,}) · output {total('output'):,} tokens\n"
            f"Cost          ${usd:.4f} at the peak price · 100 posts a day: ${usd / posts * A_MONTH:.2f} a month, half of it off-peak")


def report(args) -> int:
    folder = Folder(args.folder)
    labels, posts = folder.labels(), {p["id"]: p for p in folder.posts()}
    calls = {way: folder.calls(way) for way in WAYS if folder.calls(way)}
    if not calls:
        raise Refused("there is no answer yet")
    kept = {way: answers(c) for way, c in calls.items()}
    asked = {way: set(k["answers"]) | set(k["broken"]) for way, k in kept.items()}
    lines, details, held = [], [], []
    about = folder.about()
    for name in ("labels", "developments"):
        if about.get(name) != folder.digest(name):
            lines += [f"NOTE: the {name} were changed after the first answer. This is no longer a blind measurement.", ""]
    both = len(kept) == 2 and set.intersection(*(set(k["answers"]) for k in kept.values()))
    if both:
        lines += [f"Content of both ways is measured on the same {len(both)} posts: those both could answer.", ""]
    for way, k in kept.items():
        result = score.score({i: posts[i] for i in asked[way]}, {i: labels[i] for i in asked[way]}, **k, only=both or None)
        lines += [f"=== {way} post(s) a call ===" + ("" if len(asked[way]) == len(posts) else f"  (only {len(asked[way])} of {len(posts)} posts asked)"),
                  usage(calls[way]), "", _audited(folder, way, k, posts), "", "Automatic score against the labels, only for comparison with older trials",
                  score.text(result), ""]
        back = audits.held(k["answers"], posts)
        held += [{"way": way, **h} for h in back]
        lines += [f"Held back by the gate: {len(back)} of {sum(map(len, k['answers'].values()))} records, kept in held.json",
                  *(f"  post {h['article']}, record {h['record']}: {'; '.join(h['reasons'])}" for h in back), ""]
        details += [f"=== {way} ===", *(f"post {d['article']} · {d['field']}: {d['outcome']} · in the post {d['in_post']!r} · recorded {d['recorded']!r}"
                                         for d in result["details"]), *(f"post {f['article']} · code: {f['finding']}" for f in result["code_findings"]), ""]
    _save(folder.path / "held.json", held)
    (folder.path / "report.txt").write_text("\n".join(lines), encoding="utf-8")
    (folder.path / "details.txt").write_text("\n".join(details), encoding="utf-8")
    print("\n".join([*lines, f"Files: {folder.path} (report.txt; details.txt lists every difference; held.json)"]))
    return 0


def main(argv: list[str] | None = None, **stand_ins) -> int:
    parser = argparse.ArgumentParser(prog="radar_v5.trial", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    commands = {name: sub.add_parser(name) for name in ("pick", "sheet", "run", "audit", "report")}
    for p in commands.values():
        p.add_argument("folder", type=Path)
    commands["pick"].add_argument("--count", type=int, default=COUNT, choices=range(1, 41), metavar="1-40")
    commands["pick"].add_argument("--ids", type=lambda text: list(dict.fromkeys(int(n) for n in text.replace(",", " ").split())))
    commands["pick"].add_argument("--db", type=Path)
    commands["pick"].add_argument("--skip", type=Path, action="append", default=[], help="an older trial folder whose posts are not taken again")
    commands["run"].add_argument("--pay", action="store_true")
    commands["run"].add_argument("--calls", type=int, choices=range(1, 100), metavar="N", help="at most this many calls now")
    for name in ("run", "audit"):
        commands[name].add_argument("--way", choices=list(WAYS), default="one")
    commands["run"].add_argument("--ledger", type=Path, default=guards.LEDGER)
    args = parser.parse_args(argv)
    try:
        return {"pick": pick, "sheet": sheet, "run": run, "audit": audit, "report": report}[args.command](args, **stand_ins)
    except (Refused, ai.AIError, budget.CostUnknown, config.UnsafePath) as error:
        print(f"Stopped: {redact.clean(str(error))}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
