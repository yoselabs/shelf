from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import verb_cli as vc

from any_proof import store
from any_proof.capture import Setup, capture
from any_proof.model import Kind, Point, Waiver
from any_proof.repo import GitRepo
from any_proof.status import status

_KEEP_ENV = ("PATH", "HOME", "LANG", "TMPDIR")


@dataclass(frozen=True)
class Target:
    feature: str
    tip: str
    repo: Path
    points: Path
    root: Path
    main: str = "main"
    scratch: Path | None = None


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


def _report(target: Target, repo: GitRepo, tip: str, points: list[Point], waivers: list[Waiver]) -> None:
    result = status(store.latest(target.root, target.feature), points, repo, tip, waivers)
    sys.stdout.write(json.dumps({"feature": target.feature, "tip": tip, "points": [p.to_json() for p in result]}, indent=2) + "\n")


def capture_verb(target: Target) -> None:
    repo = GitRepo(target.repo, target.scratch or Path(tempfile.gettempdir()) / "any-proof-work", target.main)
    tip = repo.rev_parse(target.tip)
    points = _points(target.points)
    env = {k: v for k, v in os.environ.items() if k in _KEEP_ENV}
    capture(target.feature, tip, points, Setup(repo, target.root, env=env, main=target.main))
    _report(target, repo, tip, points, [])


def status_verb(target: Target, waivers: Path | None = None) -> None:
    repo = GitRepo(target.repo, target.scratch or Path(tempfile.gettempdir()) / "any-proof-work", target.main)
    given = [Waiver(w["acceptance"], w["words"]) for w in json.loads(waivers.read_text(encoding="utf-8"))] if waivers else []
    _report(target, repo, repo.rev_parse(target.tip), _points(target.points), given)


CLI = vc.VerbCli(
    {"capture": capture_verb, "status": status_verb},
    shared=Target,
    docs={
        "capture": "Run the recipes of the points that are not fresh, then print each point's status.",
        "status": "Print the derived status of each point; --waivers is a JSON list of acceptance and words.",
    },
)


def main(argv: list[str] | None = None) -> int:
    CLI.parse(argv if argv is not None else sys.argv[1:]).call()
    return 0
