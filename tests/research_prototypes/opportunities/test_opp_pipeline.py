import itertools
import json
import socket
import subprocess
import sys
from pathlib import Path

from research_prototypes.opportunities import __main__ as cli
from research_prototypes.opportunities import pipeline, world

ROOT = Path(__file__).resolve().parents[3]
FORBIDDEN = ("shared.db", "shared.ai", "shared.notify", "shared.drive", "shared.radar", "shared.auditor", "agents",
             "anthropic", "openai", "yfinance", "sqlite3")


def test_the_prototype_loads_no_production_part():
    code = ("import sys, research_prototypes.opportunities.__main__ as m\n"
            f"bad = [n for n in sys.modules if any(n == f or n.startswith(f + '.') for f in {FORBIDDEN!r})]\n"
            "print(bad)")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


def test_nothing_under_agents_or_shared_imports_it():
    files = itertools.chain((ROOT / "agents").rglob("*.py"), (ROOT / "shared").rglob("*.py"))
    assert [str(f) for f in files if "research_prototypes" in f.read_text(encoding="utf-8")] == []


def test_a_whole_week_needs_no_network_and_is_repeatable(data, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the prototype opened a connection")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    first, second = pipeline.week(data, "2030-03-10"), pipeline.week(data, "2030-03-10")
    assert first["snapshot"] == second["snapshot"]
    assert cli.samples(data) == cli.samples(data)


def test_the_committed_samples_are_what_the_code_writes(base_world):
    for name, text in cli.samples(base_world).items():
        assert (cli.SAMPLES / name).read_text(encoding="utf-8") == text, f"{name}: run `... opportunities samples`"
        assert "SENTETİK" in text


def test_the_command_writes_only_where_told(tmp_path, capsys):
    cli.main(["week", "--as-of", "2030-03-10", "--out", str(tmp_path)])
    cli.main(["week", "--as-of", "2030-03-17", "--previous", str(tmp_path / "2030-03-10-snapshot.json"), "--out", str(tmp_path)])
    cli.main(["evaluate", "--snapshot", str(tmp_path / "2030-03-10-snapshot.json"), "--eval-date", "2032-06-30"])
    assert sorted(p.name for p in tmp_path.iterdir()) == ["2030-03-10-snapshot.json", "2030-03-10-week.md",
                                                          "2030-03-17-snapshot.json", "2030-03-17-week.md"]
    assert "sample too small" in capsys.readouterr().out


def test_every_name_and_symbol_is_visibly_invented(base_world):
    assert all("Kurgu" in c["name"] for c in base_world.companies.values())
    assert all(s.startswith("SYN.") for s in base_world.prices)
    assert all(e["published_at"] >= "2029-01-01" for e in base_world.evidence)       # years that have not happened


def test_the_copied_radar_rules_still_match_the_radar():
    """world.py copies two rules so as not to import the AI clients; this fails when the Radar changes them."""
    from shared.radar import impacts

    assert world.PRESSURE == impacts.PRESSURE
    for attribution, state, reason, reading, metric in itertools.product(
            ("fact", "forecast", "allegation", "opinion"), ("happened", "planned", "proposed", "forecast"),
            (None, "forecast_wording", "allegation_wording", "capacity_wording"),
            (None, "explicit", "inferred"), (None, "capacity", "supply_volume")):
        claim = {"attribution": attribution, "state": state, "metric": metric, "reading": reading,
                 "reasons": [reason] if reason else []}
        assert world.claim_status(claim) == impacts.status(claim), json.dumps(claim)
