"""uv run python -m tests.radar.digest.render_examples      the three made-up messages of docs/RADAR_DAILY_DIGEST.md, on stdout"""

import os
import tempfile
from pathlib import Path

import pytest

from shared import db as dbmod
from shared.radar import digest
from shared.radar.digest import delivery, source
from shared.radar.digest.options import Options
from shared.radar.digest.render import render
from tests.radar.digest.scenarios import DAY, NOW, SCENARIOS


def message(name: str, folder: Path) -> str:
    """One scenario in a database of its own under `folder`."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("DATA_DIR", str(folder / name))
        dbmod.init()
        conn = dbmod.connect()
        try:
            SCENARIOS[name](conn, monkeypatch)
        finally:
            conn.close()
        options = Options()
        reader = source.connect()
        try:
            return render(digest.build(reader, DAY, NOW, options, delivery.previous_failed(DAY, "telegram")), options)
        finally:
            reader.close()


if __name__ == "__main__":
    os.environ.pop("DEEPSEEK_API_KEY", None)
    with tempfile.TemporaryDirectory() as temp:
        for key in SCENARIOS:
            print(f"===== {key} =====\n{message(key, Path(temp))}\n")
