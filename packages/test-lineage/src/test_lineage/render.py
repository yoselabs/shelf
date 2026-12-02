"""Markdown for the ranking and the change report."""

from __future__ import annotations

from .change import Report  # noqa: TC001
from .rank import Ranked  # noqa: TC001
from .shape import Shape  # noqa: TC001


def _delta(a: int | None, b: int) -> str:
    return f"{b}" if a is None or a == b else f"{a}->{b}"


def _cell(old: Shape | None, new: Shape, attr: str) -> str:
    return _delta(getattr(old, attr) if old else None, getattr(new, attr))


def render_rank(ranked: list[Ranked], top: int = 50) -> str:
    aimed = [r for r in ranked if r.aimed]
    lines = [
        "# Test lineage",
        "",
        f"- Functions: {len(ranked)}; aimed at by at least one unit test: {len(aimed)}.",
        "- `aimed`: unit tests whose act target is the function, resolved through the test file's imports. Static: no coverage.",
        "- `fan-out` is the count of distinct collaborators (distinct collaborators). `cc`: radon-style complexity. `st`: statements.",
        "",
        "| # | function | aimed | fan-out | cc | st |",
        "|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(aimed[:top], 1):
        s = r.shape
        file, qual = r.key.split("::", 1)
        lines.append(f"| {i} | `{file}:{s.line} {qual}` | {r.aimed} | {s.fanout} | {s.cc} | {s.stmts} |")
    return "\n".join(lines) + "\n"


def render_change(rep: Report) -> str:
    lines = []
    if rep.rows:
        lines.append(f"{'':4} {'function':60} {'cc':>7} {'br':>7} {'st':>7} {'fan':>7} {'aimed':>5}  io")
    for r in rep.rows:
        mark = "FLAG" if r.gate else ("note" if r.note else "")
        cells = [_cell(r.old, r.new, a) for a in ("cc", "branches", "stmts", "fanout")]
        extra = f"  [{'; '.join(r.gate + r.note)}]" if r.gate or r.note else ""
        io = ",".join(r.new.io) or "-"
        lines.append(f"{mark:4} {r.key[-60:]:60} " + " ".join(f"{c:>7}" for c in cells) + f" {r.aimed:>5}  {io}{extra}")
    lines.append(f"change-report: base {rep.base[:8]}, {rep.n_files} files, {len(rep.rows)} changed functions, {rep.n_gate} over a cap")
    return "\n".join(lines) + "\n"
