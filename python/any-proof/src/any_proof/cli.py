from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from any_proof import store
from any_proof.capture import Setup, capture
from any_proof.model import Kind, Point, Waiver
from any_proof.repo import GitRepo
from any_proof.status import status


def _points(path: Path) -> list[Point]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [
        Point(
            acceptance=entry["acceptance"],
            kind=Kind(entry["kind"]),
            command=tuple(entry.get("command", ())),
            scope=tuple(entry.get("scope", ())),
            before=bool(entry.get("before", False)),
            before_may_be_absent=bool(entry.get("before_may_be_absent", False)),
            timeout=float(entry.get("timeout", 120)),
        )
        for entry in raw
    ]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="any-proof", description="Make and read proof for the acceptance points of a feature.")
    sub = parser.add_subparsers(dest="verb", required=True)
    for name, text in (("capture", "run the recipes of points that are not fresh"), ("status", "print the derived status of each point")):
        verb = sub.add_parser(name, help=text, description=text)
        verb.add_argument("--feature", required=True)
        verb.add_argument("--tip", required=True, help="commit to prove")
        verb.add_argument("--repo", type=Path, required=True)
        verb.add_argument("--points", type=Path, required=True, help="JSON list of acceptance points and their recipes")
        verb.add_argument("--root", type=Path, required=True, help="evidence folder, e.g. .yose/evidence")
        verb.add_argument("--main", default="main")
        verb.add_argument("--scratch", type=Path, default=Path(tempfile.gettempdir()) / "any-proof-work")
    sub.choices["status"].add_argument("--waivers", type=Path, help="JSON list of {acceptance, words}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    repo = GitRepo(args.repo, args.scratch, args.main)
    points = _points(args.points)
    tip = repo._git("rev-parse", args.tip)  # noqa: SLF001
    if args.verb == "capture":
        capture(args.feature, tip, points, Setup(repo, args.root, args.main))
    found = store.latest(args.root, args.feature)
    waivers: list[Waiver] = []
    if args.verb == "status" and args.waivers:
        waivers = [Waiver(w["acceptance"], w["words"]) for w in json.loads(args.waivers.read_text(encoding="utf-8"))]
    result = status(found, points, repo, tip, waivers)
    sys.stdout.write(json.dumps({"feature": args.feature, "tip": tip, "points": [p.to_json() for p in result]}, indent=2) + "\n")
    return 0
