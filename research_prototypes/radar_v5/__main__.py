"""Free and offline: this command has no way to call a model.

    uv run python -m research_prototypes.radar_v5 request POSTS.json [--per-call 1|5]      what would be sent, per call
    uv run python -m research_prototypes.radar_v5 labels POSTS.json LABELS.json            are the labels usable?
    uv run python -m research_prototypes.radar_v5 score POSTS.json LABELS.json ANSWERS.json [--against OTHER.json] [--details]

ANSWERS.json: a list of {"asked": [post ids], "response": DeepSeek's raw answer, "form": schema.FORM}, one item per call (no "form":
an answer of the first trial). Real posts, labels and answers
stay in the data folder, never in git. Made-up examples: research_prototypes/radar_v5/samples/."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from research_prototypes.radar_v5 import request, score


def _json(path: str):
    return json.loads(Path(path).expanduser().read_text(encoding="utf-8"))


def answers(kept: list[dict]) -> dict:
    out: dict = {"answers": {}, "broken": {}}
    for call in kept:
        if set(call["asked"]) & (set(out["answers"]) | set(out["broken"])):
            raise SystemExit("a post was asked twice in this file; keep every trial in its own file")
        got = request.read(call["response"], call["asked"], call.get("form", 1))
        out["answers"].update(got.records)
        out["broken"].update(got.broken)
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="radar_v5", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    ask = sub.add_parser("request")
    ask.add_argument("posts")
    ask.add_argument("--per-call", type=int, default=1)
    lab = sub.add_parser("labels")
    mark = sub.add_parser("score")
    for p in (lab, mark):
        p.add_argument("posts")
        p.add_argument("labels")
    mark.add_argument("answers")
    mark.add_argument("--against")
    mark.add_argument("--details", action="store_true")
    args = parser.parse_args(argv)
    given = _json(args.posts)
    if args.command == "request":
        for n, some in enumerate(request.batches(given, args.per_call), 1):
            sent = request.body(some)
            print(f"call {n}: posts {[p['id'] for p in some]} · {len(json.dumps(sent, ensure_ascii=False).encode()):,} bytes · "
                  f"answer limit {sent['max_tokens']:,} tokens")
        return
    posts, labels = {p["id"]: p for p in given}, {int(k): v for k, v in _json(args.labels).items()}
    try:
        if args.command == "labels":
            score.check_labels(labels, posts)
            print(f"{len(labels)} posts labelled, {sum(map(len, labels.values()))} records: usable")
            return
        first = answers(_json(args.answers))
        results = [score.score(posts, labels, **first)]
        if args.against:
            both = score.compare(posts, labels, first, answers(_json(args.against)))
            print(f"Content is compared on the {both['posts_in_both']} posts both could answer.\n")
            results = [both["first"], both["second"]]
    except score.LabelError as error:
        raise SystemExit(f"labels: {error}") from None
    for result in results:
        print(score.text(result), end="\n\n")
        if args.details:
            for d in result["details"]:
                print(f"  post {d['article']} · {d['field']}: {d['outcome']} · in the post {d['in_post']!r} · recorded {d['recorded']!r}")
            for f in result["code_findings"]:
                print(f"  post {f['article']} · code: {f['finding']}")


if __name__ == "__main__":
    main()
