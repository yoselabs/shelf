"""The per-change report: each function whose body or signature differs from a base, its shape before and after, its tests.

A row is flagged when the change grows a function past a cap. Growth only: functions already over a cap pass
until they are touched in the wrong direction.

    cc      rises and ends above 10
    fan-out rises and ends above 12
    io      gains a kind and ends with two or more (a note, never a gate: blind behind collaborators)
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .rank import default_packages, rank
from .shape import Shape, functions

if TYPE_CHECKING:
    from pathlib import Path

CC_CAP = 10
FANOUT_CAP = 12
IO_CAP = 1


@dataclass(frozen=True)
class Row:
    key: str  # `file::qual`
    old: Shape | None
    new: Shape
    gate: list[str]
    note: list[str]
    aimed: int


@dataclass(frozen=True)
class Report:
    base: str
    n_files: int
    rows: list[Row] = field(default_factory=list)

    @property
    def n_gate(self) -> int:
        return sum(1 for r in self.rows if r.gate)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False, timeout=60)


def _read_at(root: Path, ref: str | None, path: str) -> str | None:
    """`path` at `ref`, or in the working tree when `ref` is None; None when it does not exist."""
    if ref is None:
        p = root / path
        return p.read_text(encoding="utf-8") if p.exists() else None
    r = _git(root, "show", f"{ref}:{path}")
    return r.stdout if r.returncode == 0 else None


def flags(old: Shape | None, new: Shape) -> tuple[list[str], list[str]]:
    """Gate flags (cc, fan-out) and report-only flags (io) for one changed function."""
    o_cc, o_fo, o_io = (old.cc, old.fanout, set(old.io)) if old else (0, 0, set())
    gate: list[str] = []
    note: list[str] = []
    if new.cc > CC_CAP and new.cc > o_cc:
        gate.append(f"cc {o_cc}->{new.cc} > {CC_CAP}")
    if new.fanout > FANOUT_CAP and new.fanout > o_fo:
        gate.append(f"fan-out {o_fo}->{new.fanout} > {FANOUT_CAP}")
    gained = sorted(set(new.io) - o_io)
    if gained and len(new.io) > IO_CAP:
        note.append(f"io +{','.join(gained)} -> {','.join(new.io)}")
    return gate, note


def change_report(
    root: Path,
    *,
    base: str | None = None,
    head: str | None = None,
    src: str = "src",
    tests: str = "tests",
    packages: list[str] | None = None,
) -> Report:
    """Compare `head` (default: the working tree) with `base` (default: merge-base of main and HEAD).

    No base given and no merge-base with main: an empty report (base `none`), nothing to compare.
    """
    if base is None:
        mb = _git(root, "merge-base", "main", "HEAD")
        if mb.returncode != 0:
            return Report("none", 0, [])
        base = mb.stdout.strip()
    pkgs = packages or default_packages(root, src)
    diff = _git(root, "diff", "--name-only", *([base, head] if head else [base]), "--", src).stdout.split()
    changed = [p for p in diff if p.endswith(".py")]
    aimed = {r.key: r.aimed for r in rank(root, tests, src, pkgs)} if head is None else {}
    rows: list[Row] = []
    for path in changed:
        old_fns = functions(_read_at(root, base, path))
        for q, new in functions(_read_at(root, head, path)).items():
            old = old_fns.get(q)
            if old is not None and old.src_hash == new.src_hash:
                continue
            gate, note = flags(old, new)
            rows.append(Row(f"{path}::{q}", old, new, gate, note, aimed.get(f"{path}::{q}", 0)))
    return Report(base, len(changed), rows)
