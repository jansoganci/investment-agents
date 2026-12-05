"""Writing the files (EXPORT_PLAN 1.5, 3, 4). A file is written to a temp name and then moved into place, so a reader never sees half
a file; a `final: true` file is never written again."""

from __future__ import annotations

import json
import os
from pathlib import Path

from shared import clock, drive
from shared.export import allowlist, weeks


def folder() -> Path:
    return drive.export_dir()


def path(week: str) -> Path:
    return folder() / f"{week}.json"


def read(week: str) -> dict | None:
    p = path(week)
    if not p.is_file():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def _put(p: Path, doc: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def written_weeks() -> list[str]:
    if not folder().is_dir():
        return []
    found = []
    for p in folder().glob("*.json"):
        if weeks.WEEK_RE.match(p.stem):
            found.append(p.stem)
    return sorted(found, key=weeks.monday)


def write_week(doc: dict) -> bool:
    """Writes the weekly file and rebuilds index.json and latest.json. False (nothing written) when the week is already final."""
    allowlist.check(doc)
    old = read(doc["week"])
    if old is not None and old.get("final") is True:
        return False
    _put(path(doc["week"]), doc)
    refresh()
    return True


def refresh() -> None:
    """index.json and latest.json from the weekly files in the folder."""
    found = written_weeks()
    if not found:
        return
    index = {"schema": 1, "sample": False, "latest": found[-1], "generated_at": clock.utc_iso(),
             "weeks": weeks.span(found[0], found[-1])}
    allowlist.check_index(index)
    _put(folder() / "index.json", index)
    _put(folder() / "latest.json", read(found[-1]))
