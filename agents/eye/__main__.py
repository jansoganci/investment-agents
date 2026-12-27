"""uv run python -m agents.eye                  one pass: the new posts of both sites (slow: up to ~35 minutes)
uv run python -m agents.eye --accept-many     the same, but read even when more than 200 new addresses are found
uv run python -m agents.eye --scheduled --slot 07:00    what a schedule adds, so the report knows which pass this was
uv run python -m agents.eye.report today|week|errors    what the passes did (reads only)
The first run of a site only records its addresses as seen (nothing is read). After the reading: a one-sentence summary of each new
post (cheap model), the new tags classified, and the day's list appended to Inbox/YYYY-MM-DD.md."""

from __future__ import annotations

import re
import sys

from agents.eye import run
from shared import config, notify
from shared import db as dbmod
from shared import runlog

USAGE = "usage: python -m agents.eye [--accept-many] [--scheduled] [--slot HH:MM]"
SLOT = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")


def parse(argv: list[str]) -> tuple[set[str], str | None, list[str]] | None:
    """(flags, slot, notes), or None for an argument this does not know. A bad slot is noted and ignored: it never stops a pass."""
    flags, slot, notes = set(), None, []
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg in ("--accept-many", "--scheduled"):
            flags.add(arg)
        elif arg == "--slot":
            value = rest.pop(0) if rest and not rest[0].startswith("--") else ""
            if SLOT.fullmatch(value):
                slot = value
            else:
                notes.append("--slot needs a time as HH:MM; it was ignored.")
        else:
            return None
    if slot and "--scheduled" not in flags:
        notes.append("--slot counts only together with --scheduled; it was ignored.")
        slot = None
    return flags, slot, notes


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    parsed = parse(argv)
    if parsed is None:
        print(USAGE)
        return 2
    flags, slot, notes = parsed

    def work(job):
        conn = dbmod.connect()
        try:
            skip = (config.settings().get("eye") or {}).get("skip_sites") or []
            result = run.Result(notes=list(notes))
            try:
                run.run_pass(conn, accept_many="--accept-many" in flags, ai_stage=True, run=job, skip=skip, result=result,
                             triggered_by="scheduled" if "--scheduled" in flags else "unknown", slot=slot)
            except BaseException:
                if result.warning():          # what was already lost is said even when the pass then fails
                    print(notify.message("EYE · pass", result.warning()), flush=True)
                raise
            return result.message()
        finally:
            conn.close()

    return runlog.job_main("eye", work)


if __name__ == "__main__":
    sys.exit(main())
