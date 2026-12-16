"""`blueprint apply ROW`: the install fix of a failing role row, shown as a diff first, applied only on the owner's yes.

ADR 0042: a missing tool is Blueprint's duty. A fix is a function of the repo: it returns the file edits and the commands it
would make, or None when it has nothing to do. Without `--yes` nothing is written and no command runs.
"""

from __future__ import annotations

import difflib
import json
import subprocess
import sys
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from blueprint.runner import run

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    Runner = Callable[[list[str], Path], int]

_COVERAGE_ROW = "stack.node.coverage"
_C8_FLAGS = "c8 --check-coverage --lines 80"
_TIMEOUT = 600  # a package install finishes in seconds; a hang is a failure, never a wait
_C8_ADD = ["pnpm", "add", "-D", "-E", "c8"]


@dataclass(frozen=True)
class Result:
    """What `apply` did (`applied`) or would do (`diff`); `message` says why when it did nothing."""

    applied: bool
    diff: str = ""
    message: str = ""


@dataclass(frozen=True)
class Fix:
    """Commands to run, then files to write (path -> new text); `before` holds the old text for the diff."""

    commands: list[list[str]] = field(default_factory=list)
    before: dict[str, str] = field(default_factory=dict)
    after: dict[str, str] = field(default_factory=dict)


def _json_indent(text: str) -> int:
    for line in text.splitlines()[1:]:
        if line.startswith(" "):
            return len(line) - len(line.lstrip(" "))
    return 2


def _c8_for_a_test_script(root: Path) -> Fix | None:
    """A node project whose tests are a script with no coverage tool: c8 wraps the script and enforces a floor."""
    manifest = root / "package.json"
    if not manifest.is_file():
        return None
    text = manifest.read_text(encoding="utf-8")
    data = json.loads(text)
    script = (data.get("scripts") or {}).get("test", "")
    deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
    if not script or "vitest" in deps or "--check-coverage" in script:
        return None
    data["scripts"]["test"] = f"{_C8_FLAGS} {script}"
    new = json.dumps(data, indent=_json_indent(text), ensure_ascii=False) + ("\n" if text.endswith("\n") else "")
    return Fix(commands=[] if "c8" in deps else [_C8_ADD], before={"package.json": text}, after={"package.json": new})


_FIXES: dict[str, Callable[[Path], Fix | None]] = {_COVERAGE_ROW: _c8_for_a_test_script}


def _diff(fix: Fix) -> str:
    lines = [f"run: {' '.join(c)}" for c in fix.commands]
    for rel, new in fix.after.items():
        old = fix.before.get(rel, "")
        lines.extend(difflib.unified_diff(old.splitlines(), new.splitlines(), f"a/{rel}", f"b/{rel}", lineterm=""))
    return "\n".join(lines)


def _run_command(argv: list[str], cwd: Path) -> int:
    return subprocess.run(argv, cwd=cwd, check=False, timeout=_TIMEOUT).returncode


def apply(root: Path, row_id: str, *, yes: bool, runner: Runner = _run_command, env: Mapping[str, str] | None = None) -> Result:
    """Show the fix for `row_id`, and with `yes` make it. Nothing to fix, or no fix known: a Result that says so."""
    if row_id not in _FIXES:
        return Result(applied=False, message=f"{row_id}: no fix Blueprint can apply; the row's install text says what to do")
    rows = {r.id: r for r in run(root, env=dict(env) if env is not None else None).rows}
    row = rows.get(row_id)
    if row is None or not row.verdict.is_bad:
        return Result(applied=False, message=f"{row_id}: nothing to apply, the row is not failing")
    fix = _FIXES[row_id](root)
    if fix is None:
        return Result(applied=False, message=f"{row_id}: nothing to apply here")
    diff = _diff(fix)
    if not yes:
        return Result(applied=False, diff=diff, message="dry run: nothing written; rerun with --yes to apply")
    for argv in fix.commands:
        if runner(argv, root) != 0:
            return Result(applied=False, diff=diff, message=f"`{' '.join(argv)}` failed; nothing else was written")
    for rel in fix.after:  # the command may have changed the file: edit what is on disk now
        target = root / rel
        if rel == "package.json" and fix.commands:
            data = json.loads(target.read_text(encoding="utf-8"))
            data.setdefault("scripts", {})["test"] = json.loads(fix.after[rel])["scripts"]["test"]
            target.write_text(json.dumps(data, indent=_json_indent(fix.before[rel]), ensure_ascii=False) + "\n", encoding="utf-8")
        else:
            target.write_text(fix.after[rel], encoding="utf-8")
    return Result(applied=True, diff=diff, message="applied")


def command(root: Path, row_id: str, *, yes: bool, env: Mapping[str, str]) -> int:
    """The `apply` verb: print the diff and the message; exit 1 when a fix was wanted and not made."""
    result = apply(root, row_id, yes=yes, env=env)
    if result.diff:
        sys.stdout.write(result.diff + "\n")
    sys.stdout.write(result.message + "\n")
    return 0 if result.applied or (not yes and result.diff) else 1
