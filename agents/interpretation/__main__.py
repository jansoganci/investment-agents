"""uv run python -m agents.interpretation "QUESTION" [--from DAY] [--to DAY] [--record FILE]

Answers one question of mine from the stored posts, over the ChatGPT subscription (docs/INTERPRETATION_AGENT.md). It runs only when I ask:
nothing schedules it and it asks itself nothing. The database is only read. `--record` writes what was searched, kept and dropped as JSON
into a new file outside the repository."""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

from agents.interpretation import ask, render
from shared import clock, config, notify
from shared import db as dbmod
from shared.radar import find
from shared.radar.codex import CodexExecutor
from shared.radar.executor import Failed, NotSent, QuotaExhausted

TITLE = "AGENT 5"
USAGE = 'usage: python -m agents.interpretation "QUESTION" [--from DAY] [--to DAY] [--record FILE]'


def _arguments(argv: list[str]) -> tuple[str, dict] | None:
    if not argv or not argv[0].strip() or argv[0].startswith("--") or len(argv) % 2 == 0:
        return None
    flags = dict(zip(argv[1::2], argv[2::2]))
    return (argv[0].strip(), flags) if len(flags) == len(argv) // 2 and set(flags) <= {"--from", "--to", "--record"} else None


def _stop(text: str) -> int:
    print(notify.message(TITLE, [text]))
    return 1


def main(argv: list[str] | None = None, executor=None) -> int:
    given = _arguments(sys.argv[1:] if argv is None else argv)
    if given is None:
        print(USAGE)
        return 2
    question, flags = given
    record = Path(flags["--record"]).expanduser().resolve() if "--record" in flags else None
    if record and (config.ROOT in record.parents or record.exists() or not record.parent.is_dir()):
        return _stop("Kayıt dosyası depo dışında, var olan bir klasörde ve yeni bir dosya olmalı. Soru sorulmadı.")
    settings = config.settings()
    executor = executor or CodexExecutor(settings["radar"]["enrich"]["codex"])
    if problem := executor.problem():
        return _stop(f"Soru sorulmadı: {problem}")
    try:
        result = ask.answer(question, find.open_archive(), executor, settings["interpretation"], since=flags.get("--from"),
                            until=flags.get("--to"))
    except (find.BadSearch, dbmod.DatabaseMissing, NotSent) as error:
        return _stop(f"Soru cevaplanmadı: {error}")
    except QuotaExhausted as error:
        until = f" Yeniden açılma: {clock.show(error.resume_at)}." if error.resume_at else ""
        return _stop(f"ChatGPT kotası doldu, soru cevaplanmadı.{until}")
    except Failed as error:
        return _stop(f"Model kullanılabilir bir cevap vermedi, yarım cevap gösterilmiyor: {error}")
    if record:
        record.write_text(json.dumps(dataclasses.asdict(result), ensure_ascii=False, indent=1), encoding="utf-8")
    print(notify.message(TITLE, render.lines(result), cut=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
