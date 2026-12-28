"""uv run python -m shared.radar.digest preview [--date YYYY-MM-DD]     print the message; nothing is recorded
uv run python -m shared.radar.digest run                             the scheduled job: print it once per day
uv run python -m shared.radar.digest status --date YYYY-MM-DD        what the ledger says about one day
uv run python -m shared.radar.digest mark --date YYYY-MM-DD --delivered | --failed
                                                                     the transport's answer (--failed: send it again)

`run` prints nothing when there is nothing to send, and a scheduler delivers nothing for empty output. Running it again is
safe. The database is only read. Nothing is scheduled by this module."""

from __future__ import annotations

import sys
import traceback
from datetime import date

from shared import clock, notify, redact
from shared.radar import digest as digests
from shared.radar.digest import delivery, source
from shared.radar.digest.options import load
from shared.radar.digest.render import render

USAGE = ("usage: python -m shared.radar.digest preview [--date D] | run | status --date D | "
         "mark --date D --delivered|--failed")
TARGET = "telegram"


def _message(day: str, options, now) -> str:
    conn = source.connect()
    try:
        return render(digests.build(conn, day, now, options, delivery.previous_failed(day, TARGET)), options)
    finally:
        conn.close()


def _print(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()                      # a closed pipe must count as a failed delivery


def _day(args: list[str]) -> str | None:
    if len(args) >= 2 and args[0] == "--date":
        try:
            return date.fromisoformat(args[1]).isoformat()
        except ValueError:
            return None
    return None


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    command, rest = (argv[0], argv[1:]) if argv else (None, [])
    now = clock.now_utc()
    if command == "preview" and (not rest or (len(rest) == 2 and _day(rest))):
        options = load()
        print(_message(_day(rest) or clock.today_local(now), options, now))
        return 0
    if command == "run" and not rest:
        return _run(now)
    if command == "status" and len(rest) == 2 and _day(rest):
        found = delivery.state(_day(rest), TARGET)
        print(f"{_day(rest)}: {found.last or 'nothing recorded'}" + (f" · {found.attempts} attempt(s)" if found.attempts else ""))
        return 0
    if command == "mark" and len(rest) == 3 and _day(rest) and rest[2] in ("--delivered", "--failed"):
        if delivery.mark(_day(rest), TARGET, rest[2] == "--delivered", now):
            return 0
        print(f"Nothing was handed over for {_day(rest)} (or a run holds the lock).", file=sys.stderr)
        return 1
    print(USAGE, file=sys.stderr)
    return 2


def _run(now) -> int:
    try:
        options = load()
        day = delivery.due_day(now, TARGET, options)
        if day is None:
            return 0
        outcome = delivery.deliver(day, TARGET, lambda: _message(day, options, now), _print, now, options)
    except Exception as error:  # noqa: BLE001 — the job's failure must be seen, not silent
        try:
            tell = delivery.tell_error(clock.today_local(now), TARGET, now)
        except OSError:                     # no data folder to remember it in: say it
            tell = True
        if tell:
            print(notify.error("radar-digest", redact.clean(f"{type(error).__name__}: {error}")))
        traceback.print_exc(file=sys.stderr)
        return 1
    if outcome not in ("sent", "duplicate"):
        print(f"radar-digest {day}: {outcome}", file=sys.stderr)
    return 1 if outcome in ("failed", "gave_up") else 0


if __name__ == "__main__":
    sys.exit(main())
