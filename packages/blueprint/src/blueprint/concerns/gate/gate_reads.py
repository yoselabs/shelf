"""`gate.test-reads-match`: every `reads` glob of a test unit matches a file, read from the module folder (shelf-nbmm.197).

A unit's key hashes the files its `reads` globs match, relative to the folder of the `pyproject.toml` that declares the unit. A glob
written from the repo root (`contract/**` in `backend/pyproject.toml`) matches nothing there: the key then ignores a file the tests read,
and a change to it skips the unit. `blueprint gate test` already names it when it runs; this row names it in the audit.
"""

from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

from blueprint import gate_units
from blueprint.model import Context, Finding, failing, not_applicable, passing

if TYPE_CHECKING:
    from pathlib import Path

_PYTHON = ("python", "python-uv")


def _matches_tracked(root: Path, folder: str, glob: str, visible: set[str]) -> bool:
    return any(
        posixpath.normpath(posixpath.join(folder, f.relative_to(root).as_posix())) in visible for f in gate_units.read_files(root, glob)
    )


def _dead_glob_fix(ctx: Context, folder: str, glob: str, visible: set[str]) -> str:
    """The glob written from the module folder when the repo root's own reading of it matches a file, else the instruction to delete it."""
    from_here = posixpath.join(posixpath.relpath(".", folder), glob)
    if folder != "." and _matches_tracked(ctx.path(folder), folder, from_here, visible):
        return f"`{glob}` -> `{from_here}`"
    return f"delete `{glob}`: it matches no file from `{folder}` or from the repo root"


def reads_match(ctx: Context) -> Finding:
    """Name each `reads` glob of a test unit that matches no tracked file below its module folder, with the glob that would."""
    listing = ctx.listing()
    if listing is None:
        return ctx.not_a_repository()
    visible = set(listing.visible)
    folders = sorted({folder for stack, folder in ctx.profile.stack_folders if stack in _PYTHON})
    declared = [(folder, unit, glob) for folder in folders for unit, glob in gate_units.declared_reads(ctx.path(folder))]
    if not declared:
        return not_applicable("no test unit declares `reads`")
    dead = [(f, u, g) for f, u, g in declared if not _matches_tracked(ctx.path(f), f, g, visible)]
    if not dead:
        return passing(f"{len(declared)} `reads` glob(s), each matching a tracked file below its module folder")
    evidence = "; ".join(
        f"{posixpath.join(f, 'pyproject.toml')} unit {u}: reads `{g}` matches no tracked file below {f}/" for f, u, g in dead
    )
    fixes = "; ".join(f"{posixpath.join(f, 'pyproject.toml')} unit {u}: {_dead_glob_fix(ctx, f, g, visible)}" for f, u, g in dead)
    return failing(evidence, f"`reads` is read from the module folder; change each glob: {fixes}")
