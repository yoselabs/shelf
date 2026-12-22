"""The fix of a failing row, shown as a diff in the Plan of bare `blueprint` and applied by `apply --approve DIGEST` (ADR 0042).

A fix is a function of the repo: it returns the commands it would run, the edits it would make and the files it would delete or
create, or None when it has nothing to do. Without `yes` nothing is written and no command runs.
"""

from __future__ import annotations

import difflib
import re
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint.concerns.tools import banned
from blueprint.model import REGISTRY, Context, fix_of
from blueprint.profile import detect, load_state
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from blueprint.fix import Fix
    from blueprint.runner import Row

    Runner = Callable[[list[str], Path], int]

_TIMEOUT = 600  # a package install finishes in seconds; a hang is a failure, never a wait
_RECIPE_LINE = re.compile(r"^\S+:\d+ ")
# The one slow check a fix does not need: it runs `just check` in a fresh clone, and `status.apply` verifies once after its last write.
_VERIFIED_AT_THE_END = frozenset({"gate.clean-clone"})


@dataclass(frozen=True)
class Result:
    """What `apply` did (`applied`) or would do (`diff`); `message` says why when it did nothing."""

    applied: bool
    diff: str = ""
    message: str = ""


def _diff(root: Path, fix: Fix) -> str:
    lines = [f"run: {' '.join(c)}" for c in fix.commands]
    for rel, edit in fix.edits.items():
        old = (root / rel).read_text(encoding="utf-8")
        lines.extend(difflib.unified_diff(old.splitlines(), edit(old).splitlines(), f"a/{rel}", f"b/{rel}", lineterm=""))
    lines += [f"delete: {rel}" for rel in fix.deletes]
    lines += [f"create: {rel}" for rel in fix.creates]
    lines += [f"then run: {' '.join(c)}" for c in fix.after]
    return "\n".join(lines)


def _run_command(argv: list[str], cwd: Path) -> int:
    return subprocess.run(argv, cwd=cwd, check=False, timeout=_TIMEOUT).returncode


def _context(root: Path, env: Mapping[str, str]) -> Context:
    state = load_state(root)
    return Context(repo=root, profile=detect(root, state), settings=state.settings, env=dict(env))


def _left_over(root: Path, env: Mapping[str, str]) -> str:
    """Recipe lines that still run a foreign tool: the engine names them, an owner or agent edits them."""
    family = next(f for f in banned.families() if f.id == "biome-only")
    lines = [item for items in banned.evidence(_context(root, env), family).values() for item in items if _RECIPE_LINE.match(item)]
    return "; still to edit by hand: " + ", ".join(lines) if lines else ""


def _write_files(root: Path, fix: Fix) -> None:
    """The fix's edits, creates and deletes."""
    for rel, edit in fix.edits.items():  # the commands may have changed the file: edit what is on disk now
        target = root / rel
        target.write_text(edit(target.read_text(encoding="utf-8")), encoding="utf-8")
    for rel, text in fix.creates.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    for rel in fix.deletes:
        (root / rel).unlink(missing_ok=True)


def _first_failure(commands: list[list[str]], runner: Runner, root: Path) -> str:
    """The first command that exits non-zero, as a line; empty when all pass."""
    return next((" ".join(argv) for argv in commands if runner(argv, root) != 0), "")


def _execute_fix(root: Path, fix: Fix, runner: Runner) -> str:
    """Run the fix: commands, file changes, `after`. The failure message of the first command that fails, empty when all went through."""
    failed = _first_failure(fix.commands, runner, root)
    if failed:
        return f"`{failed}` failed; nothing else was written"
    _write_files(root, fix)
    failed = _first_failure(fix.after, runner, root)
    return f"`{failed}` failed after the files were written" if failed else ""


def apply(root: Path, row_id: str, *, yes: bool, env: Mapping[str, str], runner: Runner = _run_command) -> Result:
    """Show the fix for `row_id`, and with `yes` make it. Nothing to fix, or no fix known: a Result that says so."""
    fixer = fix_of(row_id)
    if fixer is None:
        return Result(applied=False, message=f"{row_id}: no fix Blueprint can apply; the row's install text says what to do")
    concern = next((chk.concern for chk in REGISTRY if chk.id == row_id), None)  # None: a row of a multi-row check, the whole audit
    row = next((r for r in run_audit(root, concern=concern, env=dict(env), skip=_VERIFIED_AT_THE_END).rows if r.id == row_id), None)
    if row is None or not row.verdict.is_bad:
        return Result(applied=False, message=f"{row_id}: nothing to apply, the row is not failing")
    fix = fixer(_context(root, env))
    if fix is None:
        return Result(applied=False, message=f"{row_id}: nothing to apply here")
    diff = _diff(root, fix)
    if not yes:
        return Result(applied=False, diff=diff, message="dry run: nothing written; rerun with --yes to apply")
    failure = _execute_fix(root, fix, runner)
    if failure:
        return Result(applied=False, diff=diff, message=failure)
    return Result(applied=True, diff=diff, message="applied" + _left_over(root, env))


def _fix_of_row(row: Row, root: Path, env: Mapping[str, str]) -> Fix | None:
    """The fix of a failing row, None for a passing row or one with no fix."""
    fixer = fix_of(row.id) if row.verdict.is_bad else None
    return None if fixer is None else fixer(_context(root, env))


def write_files(root: Path, env: Mapping[str, str], rows: Sequence[Row]) -> frozenset[str]:
    """The file edits, creates and deletes of every failing row's fix, never its commands; the paths written. A throwaway copy of
    the repo takes them, so a plan can judge what `apply` would leave."""
    done: set[str] = set()
    for row in rows:
        fix = _fix_of_row(row, root, env)
        if fix is None:
            continue
        for rel, edit in fix.edits.items():
            (root / rel).write_text(edit((root / rel).read_text(encoding="utf-8")), encoding="utf-8")
        for rel, text in fix.creates.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        for rel in fix.deletes:
            (root / rel).unlink(missing_ok=True)
        done |= {*fix.edits, *fix.creates, *fix.deletes}
    return frozenset(done)


def fixes(root: Path, env: Mapping[str, str], rows: Sequence[Row]) -> dict[str, str]:
    """Row id -> the diff of its fix, for each failing row that has one: what `blueprint` lists in its Plan."""
    found: dict[str, str] = {}
    for row in rows:
        fix = _fix_of_row(row, root, env)
        if fix is not None:
            found[row.id] = _diff(root, fix)
    return found
