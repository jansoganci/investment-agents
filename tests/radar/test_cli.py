import json

from shared import config, db as dbmod
from shared.db import migrations
from shared.radar import __main__ as cli
from tests.radar.helpers import article

import pytest


def recent(db):
    from shared import clock

    stamp = clock.utc_iso()
    article(db, 1, published=stamp, created=stamp)


def test_status_and_build_read_only_and_send_nothing(db, tmp_path, capsys):
    recent(db)
    assert cli.main(["status"]) == 0
    assert cli.main(["build", "--out", str(tmp_path / "out")]) == 0
    text = capsys.readouterr().out
    assert "pending 1" in text and "Nothing was sent" in text
    (file,) = (tmp_path / "out").iterdir()
    assert json.loads(file.read_text(encoding="utf-8"))["contract"] == "radar.v1"
    assert db.execute("SELECT count(*) FROM radar_deliveries").fetchone() == (0,)
    assert db.execute("SELECT count(*) FROM ai_calls").fetchone() == (0,)


def test_build_never_writes_into_the_repository(db):
    with pytest.raises(SystemExit, match="outside the repository"):
        cli.main(["build", "--out", str(config.ROOT / "radar-out")])
    assert not (config.ROOT / "radar-out").exists()


def test_translate_by_hand_does_nothing_while_switched_off(db, capsys):
    recent(db)
    assert cli.main(["translate"]) == 0
    assert "switched off" in capsys.readouterr().out
    assert db.execute("SELECT job, status, cost_usd FROM runs").fetchall() == [("radar-translate", "ok", 0)]


def test_reading_commands_do_not_upgrade_an_older_database(env):
    path = config.db_path()
    path.parent.mkdir(parents=True)
    conn = dbmod._open(path)
    dbmod.upgrade(conn, steps=migrations.STEPS[:21])
    conn.close()
    with pytest.raises(SystemExit, match="shared.db upgrade"):
        cli.main(["status"])
    conn = dbmod._open(path)
    assert dbmod.version(conn) == 21
    conn.close()


def test_usage(db, capsys):
    assert cli.main(["send"]) == 2 and "usage" in capsys.readouterr().out
