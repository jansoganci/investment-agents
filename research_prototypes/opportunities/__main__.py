"""Run by hand. Writes only where `--out` says; otherwise prints. Nothing is scheduled and nothing is sent.

    python -m research_prototypes.opportunities week --as-of 2030-03-10 [--previous FILE] [--out DIR]
    python -m research_prototypes.opportunities report --as-of 2030-03-10 --id copper-mine-halt
    python -m research_prototypes.opportunities evaluate --snapshot FILE --eval-date 2032-06-30
    python -m research_prototypes.opportunities samples          rewrite the committed sample reports
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from research_prototypes.opportunities import evaluation, pipeline, report, world

SAMPLES = Path(__file__).parent / "samples"
SAMPLE_DAY = "2030-03-10"
SAMPLE_REPORTS = {"01_bakir.md": "copper-mine-halt", "02_yapay_zeka_altyapisi.md": "ai-infrastructure",
                  "03_aluminyum_icecek.md": "aluminium-curtailment"}


def samples(data: world.World | None = None) -> dict[str, str]:
    """file name → text of every committed sample."""
    week = pipeline.week(data or world.load(), SAMPLE_DAY)
    out = {"00_hafta.md": report.week_report(week)}
    out.update({name: report.development_report(week, dev) for name, dev in SAMPLE_REPORTS.items()})
    return out


def main(argv: list | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m research_prototypes.opportunities", description="Experimental, synthetic.")
    sub = parser.add_subparsers(dest="command", required=True)
    w = sub.add_parser("week")
    w.add_argument("--as-of", required=True)
    w.add_argument("--previous", type=Path)
    w.add_argument("--out", type=Path)
    r = sub.add_parser("report")
    r.add_argument("--as-of", required=True)
    r.add_argument("--id", required=True)
    e = sub.add_parser("evaluate")
    e.add_argument("--snapshot", type=Path, required=True)
    e.add_argument("--eval-date", required=True)
    sub.add_parser("samples")
    args = parser.parse_args(argv)
    data = world.load()

    if args.command == "week":
        previous = json.loads(args.previous.read_text(encoding="utf-8")) if args.previous else None
        result = pipeline.week(data, args.as_of, previous)
        text = report.week_report(result)
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / f"{args.as_of}-week.md").write_text(text, encoding="utf-8")
            (args.out / f"{args.as_of}-snapshot.json").write_text(
                json.dumps(result["snapshot"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(text)
    elif args.command == "report":
        result = pipeline.week(data, args.as_of)
        known = sorted(a["id"] for items in result["buckets"].values() for a in items)
        if args.id not in known:
            raise SystemExit(f"Unknown on {args.as_of}: {args.id}. Known: {', '.join(known)}")
        print(report.development_report(result, args.id))
    elif args.command == "evaluate":
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
        rows = evaluation.evaluate(data, snapshot, args.eval_date)
        print("SYNTHETIC · bucket, horizon (months): events judged / all, then candidates; the rate weighs events equally")
        for g in evaluation.summarize(rows):
            rate = "sample too small for a rate" if g["rate"] is None else f"{g['rate']:.0%}"
            incomplete = ", ".join(f"{k} {v}" for k, v in g["incomplete"].items() if v) or "none"
            print(f"{g['bucket']:13} {g['months']:>2}  events {g['events_judged']}/{g['events']}  matched {g['matched']}  "
                  f"missed {g['missed']}  neutral {g['neutral']}  not directional {g['not_directional']}  "
                  f"not matured {g['not_matured']}  incomplete: {incomplete} ({g['events_incomplete']} events)  "
                  f"margins {g['margins']}  thesis {g['thesis']}  {rate}")
    else:
        SAMPLES.mkdir(exist_ok=True)
        for name, text in samples(data).items():
            (SAMPLES / name).write_text(text, encoding="utf-8")
            print(SAMPLES / name)


if __name__ == "__main__":
    main()
