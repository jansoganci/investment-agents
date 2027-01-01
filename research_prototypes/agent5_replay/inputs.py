"""What the replay reads, and how it refuses what it must not touch (docs/AGENT5_REPLAY.md).

Every message here may be shown to anybody: it names a file's role, a field, a number or a post id, and never a text, a title, an address
or a search."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from shared import config
from shared.radar import find

QUESTION = "china_coal"
ROUNDS = (1, 2)                       # PLAN, MORE
VERDICTS = ("yes", "maybe", "no", "unanswered")
# written out and not taken from Agent 5: a later change there must not change how an old record is read
OVER, UNRELATED, NOT_READ, NO_CLAIM, REMOVED, SHOWN = STAGES = (
    "over_the_limit", "judged_unrelated", "not_chosen_to_read", "read_without_claim", "claim_removed", "claim_shown")
READ_STAGES = (NO_CLAIM, REMOVED, SHOWN)
CALLS = ("plan", "more", "sift", "pick", "read", "check", "interpret")


class Refused(RuntimeError):
    """A path that must not be used. Nothing was read and nothing is written."""


class NotMeasurable(RuntimeError):
    """An input is missing, incomplete or contradicts itself. Never a pass."""


# --- paths -----------------------------------------------------------------------------------------------------------

def _live_databases() -> list[Path]:
    """The system's own database: where this machine's settings put it, with and without DATA_DIR."""
    paths = config.settings()["paths"]
    try:
        named = [config.db_path()]
    except config.UnsafePath:
        named = []
    return named + [Path(paths["data_dir"]).expanduser() / paths["database"]]


def _is_live(path: Path) -> bool:
    """By name after every link is followed, and by the file itself, so that a hard link is seen too."""
    for live in _live_databases():
        if path == live.resolve() or (live.exists() and path.exists() and os.path.samefile(path, live)):
            return True
    return False


def database(given: str) -> Path:
    path = Path(given).expanduser().resolve()
    if _is_live(path):
        raise Refused("--db is the system's own database or a link to it; give a copy")
    if not path.is_file():
        raise Refused("--db: there is no such file")
    wal = path.with_name(path.name + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise Refused("--db has an unfinished -wal file beside it: it is in use or the copy is not complete")
    return path


def input_file(given: str, flag: str) -> Path:
    path = Path(given).expanduser().resolve()
    if not path.is_file():
        raise Refused(f"{flag}: there is no such file")
    return path


def input_folder(given: str, flag: str) -> Path:
    path = Path(given).expanduser().resolve()
    if not path.is_dir():
        raise Refused(f"{flag}: there is no such folder")
    return path


def new_folder(given: str, practice: Path) -> Path:
    """Where the report goes: a folder that does not exist yet, in no git repository and not among the inputs."""
    asked = Path(given).expanduser()
    path = asked.resolve()
    if asked.is_symlink() or path.exists():
        raise Refused("--out exists already; nothing is written over")
    if not path.parent.is_dir():
        raise Refused("--out: the folder it should stand in does not exist")
    if config.ROOT in path.parents or any((folder / ".git").exists() for folder in path.parents):
        raise Refused("--out is inside a git repository; choose a place outside")
    if practice in path.parents:
        raise Refused("--out is inside --practice-dir; the inputs stay as they are")
    if any(live.resolve().parent in path.parents for live in _live_databases()):
        raise Refused("--out is inside the system's data folder")
    return path


def fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while part := file.read(1 << 20):
            digest.update(part)
    return digest.hexdigest()


# --- the copy --------------------------------------------------------------------------------------------------------

def open_copy(path: Path) -> find.Archive:
    """The posts of the copy, in the index Agent 5 searches. `immutable`: SQLite writes nothing beside the file either."""
    try:
        conn = sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)
        try:
            conn.set_authorizer(find._authorizer)
            return find.Archive(conn)
        finally:
            conn.close()
    except sqlite3.Error:
        raise NotMeasurable("the copy cannot be read as the system's database") from None


# --- JSON ------------------------------------------------------------------------------------------------------------

def _once(pairs: list[tuple]) -> dict:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError
    return out


def load(path: Path, role: str):
    """A JSON file in which no name stands twice: a repeated post id would otherwise vanish silently."""
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_once)
    except FileNotFoundError:
        raise NotMeasurable(f"{role} is missing") from None
    except (ValueError, OSError):
        raise NotMeasurable(f"{role} cannot be read, or a name stands twice in it") from None


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise NotMeasurable(message)


def _whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _numbers(keys, what: str) -> list[int]:
    """Post ids written as JSON names → numbers, in the order they stand in."""
    keys = list(keys)
    _need(all(isinstance(k, str) and k.isascii() and k.isdecimal() and str(int(k)) == k for k in keys), f"{what}: a post id is not a number")
    return [int(k) for k in keys]


def _ids(value, what: str) -> list[int]:
    _need(isinstance(value, list) and all(map(_whole, value)) and len(set(value)) == len(value), f"{what} is not a list of different post ids")
    return value


def _is_day(value) -> bool:
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


# --- Agent 5's record ------------------------------------------------------------------------------------------------

@dataclass
class Record:
    question: str
    since: str
    until: str
    archive: dict
    searches: list[dict]              # {"round", "search", "found"}, in the order they ran
    matched: int
    trail: dict[int, dict]            # {"stage", "day", "searches"}, in the order the posts were met
    sifted: dict[int, str]
    calls: list[dict]


def record(path: Path) -> Record:
    data = load(path, "the record")
    _need(isinstance(data, dict), "the record is not an object")
    for name in ("question", "since", "until", "archive", "searches", "matched", "trail", "sifted", "calls"):
        _need(name in data, f"the record has no `{name}`")
    _need(isinstance(data["question"], str) and data["question"].strip() != "", "the record's `question` is empty")
    _need(_is_day(data["since"]) and _is_day(data["until"]), "the record has no complete period")
    archive = data["archive"]
    _need(isinstance(archive, dict) and _whole(archive.get("posts")) and _is_day(archive.get("from")) and _is_day(archive.get("to")),
          "the record's `archive` is incomplete")
    searches = data["searches"]
    _need(isinstance(searches, list) and bool(searches), "the record has no searches")
    for n, s in enumerate(searches, 1):
        _need(isinstance(s, dict) and s.get("round") in ROUNDS and not isinstance(s["round"], bool) and isinstance(s.get("search"), str)
              and s["search"].strip() != "" and _whole(s.get("found")), f"the record's search {n} is incomplete")
    rounds = [s["round"] for s in searches]
    _need(rounds == sorted(rounds) and rounds[0] == 1, "the record's searches are not in the order of the rounds")
    _need(len({s["search"] for s in searches}) == len(searches), "the record holds one search twice")
    _need(_whole(data["matched"]), "the record's `matched` is not a number")
    return Record(data["question"], data["since"], data["until"], {k: archive[k] for k in ("posts", "from", "to")}, searches, data["matched"],
                  _trail(data["trail"], len(searches)), _sifted(data["sifted"]), _calls(data["calls"]))


def _trail(data, searches: int) -> dict[int, dict]:
    _need(isinstance(data, dict) and bool(data), "the record's `trail` is missing or empty")
    for post in data.values():
        _need(isinstance(post, dict) and post.get("stage") in STAGES and _is_day(post.get("day")), "the record's `trail` is incomplete")
        by = _ids(post.get("searches"), "`searches` in the record's `trail`")
        _need(bool(by) and by == sorted(by) and by[0] >= 1 and by[-1] <= searches, "the record's `trail` names a search that is not there")
    return dict(zip(_numbers(data, "the record's `trail`"), data.values()))


def _sifted(data) -> dict[int, str]:
    _need(isinstance(data, dict) and bool(data), "the record's `sifted` is missing or empty")
    _need(all(v in VERDICTS for v in data.values()), "the record's `sifted` holds an unknown verdict")
    return dict(zip(_numbers(data, "the record's `sifted`"), data.values()))


def _calls(data) -> list[dict]:
    _need(isinstance(data, list) and bool(data), "the record has no model calls")
    for call in data:
        _need(isinstance(call, dict) and call.get("name") in CALLS, "the record holds an unknown kind of call")
        _need(_whole(call.get("input")) and _whole(call.get("output")), f"a `{call['name']}` call has no token count")
    return data


# --- the marks of the search trial -----------------------------------------------------------------------------------

@dataclass
class Marks:
    question: str
    since: str
    until: str
    archive: dict
    found_before: set[int]            # what the old search returned
    related: dict[int, bool]          # the last word on every marked post; any other post is unknown
    owner_said: int                   # answers of the owner that were applied
    owner_changed: int                # … that differ from the reader's mark
    owner_open: int                   # … still asked for


def mark_files(folder: Path) -> dict[str, Path]:
    return {"results": folder / "results.json", "marks": folder / "marks" / f"{QUESTION}.json", "owner": folder / "owner.json"}


def marks(folder: Path) -> Marks:
    """The coal question only. The sealed questions are never opened: a folder of the group "measure" is refused before its marks are."""
    files = mark_files(folder)
    about = load(files["results"], "results.json")
    _need(isinstance(about, dict) and about.get("group") == "practice", "results.json is not from the practice questions")
    found = (about.get("results") or {}).get(QUESTION) if isinstance(about.get("results"), dict) else None
    _need(isinstance(found, dict), f"results.json has no `{QUESTION}`")
    _need(isinstance(found.get("question"), str) and _is_day(found.get("from")) and _is_day(found.get("to")), "the trial's question or period is missing")
    archive = about.get("archive")
    _need(isinstance(archive, dict) and all(k in archive for k in ("posts", "from", "to")), "results.json has no `archive`")
    before = _ids((found.get("ways") or {}).get("plain") if isinstance(found.get("ways"), dict) else None, "what the old search found")
    to_read = set(_ids(found.get("to_read"), "`to_read`"))
    _need(set(before) <= to_read, "a post of the old search was not given to the reader")

    given = load(files["marks"], "the marks")
    given = given.get("marks") if isinstance(given, dict) else None
    _need(isinstance(given, dict) and bool(given), "the marks are empty")
    related = dict(zip(_numbers(given, "the marks"), given.values()))
    _need(set(related) == to_read, "the marks are not exactly the posts that were given to the reader")
    _need(all(isinstance(m, dict) and isinstance(m.get("related"), bool) for m in related.values()), "a mark does not say whether its post is related")
    related = {n: m["related"] for n, m in related.items()}
    return Marks(found["question"], found["from"], found["to"], {k: archive[k] for k in ("posts", "from", "to")}, set(before),
                 *_owners_word(load(files["owner"], "owner.json"), related))


def _owners_word(data, related: dict[int, bool]) -> tuple[dict[int, bool], int, int, int]:
    """The owner's answer counts instead of the reader's; an answer that is still open (null) leaves the reader's mark."""
    parts = data.get(QUESTION) if isinstance(data, dict) else None
    _need(isinstance(parts, dict), f"owner.json has no `{QUESTION}`")
    final, said, changed, still_open = dict(related), {}, 0, 0
    for answers in parts.values():
        _need(isinstance(answers, dict), "owner.json is incomplete")
        for n, answer in zip(_numbers(answers, "owner.json"), answers.values()):
            _need(n in related, "owner.json answers for a post that was not marked")
            _need(answer is None or isinstance(answer, bool), "an answer in owner.json is neither true, false nor null")
            _need(n not in said, "owner.json asks for one post twice")
            said[n] = answer
            if answer is None:
                still_open += 1
            else:
                changed += answer != related[n]
                final[n] = answer
    return final, len(said) - still_open, changed, still_open
