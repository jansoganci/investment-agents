"""uv run python -m shared.export --sunday         Sunday 12:00: this week's file (final:false) if the chain finished ok
uv run python -m shared.export --final          Monday 00:05: the week that just ended (final:true)
uv run python -m shared.export --week 2026-W49  by hand, one week; add --dry to print instead of writing
uv run python -m shared.export --backfill       past weeks once (backfilled:true); add --dry to print instead of writing
uv run python -m shared.export --cards          by hand, this week's card file + cards/latest.json (--sunday, --final, --backfill also write card files); add --dry
uv run python -m shared.export --publish        copy the files into decision-desk, check, commit, push (docs/PUBLISH_PLAN.md)

Prints nothing when all is well (--dry and --backfill print a summary). Reads the database read-only; its only write is its `runs` row.
--publish reads no database at all, only the exported files; its `runs` row has job `publish`."""

from __future__ import annotations

import sys

from shared import runlog
from shared.export import publish, run

USAGE = "usage: python -m shared.export --sunday | --final | --week YYYY-Www [--dry] | --backfill [--dry] | --cards [--dry] | --publish"


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--sunday"]:
        work = lambda _r: run.sunday()
    elif argv == ["--final"]:
        work = lambda _r: run.final()
    elif argv[:1] == ["--week"] and len(argv) in (2, 3) and argv[2:] in ([], ["--dry"]):
        work = lambda _r: run.one(argv[1], dry=argv[2:] == ["--dry"])
    elif argv in (["--backfill"], ["--backfill", "--dry"]):
        work = lambda _r: run.backfill(dry="--dry" in argv)
    elif argv in (["--cards"], ["--cards", "--dry"]):
        work = lambda _r: run.cards_only(dry="--dry" in argv)
    elif argv == ["--publish"]:
        return runlog.job_main("publish", lambda _r: publish.publish())
    else:
        print(USAGE)
        return 2
    return runlog.job_main("export", work)


if __name__ == "__main__":
    sys.exit(main())
