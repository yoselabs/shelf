from __future__ import annotations

import json
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import audit_clone, init, receipt
from blueprint.model import Context
from blueprint.profile import detect, load_state

if TYPE_CHECKING:
    from collections.abc import Mapping

_NUL = b"\0"


@dataclass(frozen=True)
class Measure:
    generated: int
    edited: int
    merged: int
    hand_set: int


def _line_count(path: Path) -> int:
    data = path.read_bytes() if path.is_file() else b""
    return 0 if _NUL in data else data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def measure(repo: Path, listed: tuple[str, ...], standings: Mapping[str, receipt.Standing]) -> Measure:
    recorded = receipt.load(repo)
    totals = {"generated": 0, "edited": 0, "merged": 0, "hand_set": 0}
    for rel in listed:
        if rel == receipt.FILE:
            continue
        lines, standing, entry = _line_count(repo / rel), standings.get(rel), recorded.get(rel)
        if entry is None or standing == "deleted":
            totals["hand_set"] += lines
        elif standing == "edited":
            totals["edited"] += lines
        else:
            totals["merged" if entry.write == receipt.MERGED else "generated"] += lines
    return Measure(**totals)


def fresh_hashes(repo: Path, env: Mapping[str, str]) -> dict[str, str]:
    recorded = receipt.load(repo)
    context = Context(repo=repo, profile=detect(repo, load_state(repo)), env=dict(env))
    with tempfile.TemporaryDirectory(prefix="blueprint-classify-") as tmp:
        copy = Path(tmp) / repo.name
        copy.mkdir()
        if not audit_clone.snapshot(context, copy) or isinstance(init.write_plan(copy, dict(env), frozenset(), None), int):
            return {}
        return {rel: sha for rel in recorded if (sha := receipt.digest(copy, rel)) is not None}


def command(repo: Path, env: Mapping[str, str], *, as_json: bool) -> int:
    standings = receipt.classify(repo, fresh_hashes(repo, env))
    listing = Context(repo=repo, profile=detect(repo, load_state(repo)), env=dict(env)).listing()
    found = measure(repo, listing.visible if listing is not None else (), standings)
    if as_json:
        sys.stdout.write(json.dumps({"files": standings, "lines": asdict(found)}, indent=2, sort_keys=True) + "\n")
    else:
        sys.stdout.write("".join(f"{standing:8} {rel}\n" for rel, standing in sorted(standings.items())))
        sys.stdout.write(
            f"lines: generated {found.generated}, edited by hand {found.edited}, merged {found.merged}, set {found.hand_set}"
            f" ({len(standings)} recorded files)\n"
        )
    return int(any(s != "current" for s in standings.values()))
