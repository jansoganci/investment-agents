"""`radar.digest` of settings.yaml. The block does not have to exist: these defaults then apply."""

from __future__ import annotations

from dataclasses import dataclass, field, fields

from shared import config


@dataclass(frozen=True)
class Options:
    delivery_time: str = "21:00"           # Istanbul; also where one digest day ends and the next begins
    retry_hours: int = 15                  # a failed delivery is tried again until this long after the delivery time
    max_attempts: int = 3
    max_length: int = 4096                 # Telegram's limit, in UTF-16 units; one message, never split
    top: int = 5
    page_url: str = "https://karar.truecost.lol/agents/"
    # label → Yahoo symbol of the market closes shown when the price job has stored them
    prices: dict = field(default_factory=lambda: {"Brent": "BZ=F", "Altın": "GC=F", "Bakır": "HG=F", "Doğal gaz": "NG=F",
                                                  "DXY": "DX-Y.NYB"})


def load() -> Options:
    given = ((config.settings().get("radar") or {}).get("digest")) or {}
    known = {f.name for f in fields(Options)}
    unknown = set(given) - known
    if unknown:
        raise ValueError(f"radar.digest has unknown keys: {', '.join(sorted(unknown))}")
    options = Options(**given)
    hour, _, minute = str(options.delivery_time).partition(":")
    if not (hour.isdigit() and minute.isdigit() and int(hour) < 24 and int(minute) < 60):
        raise ValueError("radar.digest.delivery_time must be HH:MM")
    return options
