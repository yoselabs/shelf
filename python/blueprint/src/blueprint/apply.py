from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import agents_adoption, agents_docs, apply_transaction, code_files, gate_units, install_process, protected, values
from blueprint.concerns.gate import gate_git
from blueprint.concerns.tools import banned
from blueprint.model import REGISTRY, Context, fix_of
from blueprint.profile import detect, load_state
from blueprint.runner import run_audit
from blueprint.stacks.node.concerns import setup as node_setup

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from blueprint.fix import Fix
    from blueprint.tally import Row

    Runner = Callable[[list[str], Path], int]

_RECIPE_LINE = re.compile(r"^\S+:\d+ ")
_VERIFIED_AT_THE_END = frozenset({"gate.clean-clone"})


@dataclass(frozen=True)
class Result:
    applied: bool
    diff: str = ""
    message: str = ""
    satisfied: bool = False


def _diff(root: Path, fix: Fix) -> str:
    lines = [f"run: {' '.join(c)}" for c in fix.commands]
    for rel in sorted({*fix.edits, *fix.creates, *fix.deletes, *fix.command_files}):
        path = root / rel
        digest = gate_units.identity_hash(path.read_bytes()) if path.is_file() else "absent"
        lines.append(f"input: {rel} {digest}")
    for rel, edit in fix.edits.items():
        old = (root / rel).read_text(encoding="utf-8")
        lines.extend(difflib.unified_diff(old.splitlines(), edit(old).splitlines(), f"a/{rel}", f"b/{rel}", lineterm=""))
    for rel in fix.deletes:
        lines.append(f"delete: {rel}")
        if (root / rel).is_file():
            try:
                old = (root / rel).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                lines.append(f"binary file: {rel}")
            else:
                lines.extend(difflib.unified_diff(old.splitlines(), [], f"a/{rel}", "/dev/null", lineterm=""))
    for rel, text in fix.creates.items():
        lines.append(f"create: {rel}")
        lines.extend(difflib.unified_diff([], text.splitlines(), "/dev/null", f"b/{rel}", lineterm=""))
    lines += [f"then run: {' '.join(c)}" for c in fix.after]
    return "\n".join(lines)


def _context(root: Path, env: Mapping[str, str]) -> Context:
    state = load_state(root)
    return Context(repo=root, profile=detect(root, state), settings=state.settings, env=dict(env))


def _left_over(root: Path, env: Mapping[str, str]) -> str:
    family = next(f for f in banned.families() if f.id == "biome-only")
    lines = [item for items in banned.evidence(_context(root, env), family).values() for item in items if _RECIPE_LINE.match(item)]
    return "; still to edit by hand: " + ", ".join(lines) if lines else ""


def _write_files(root: Path, fix: Fix) -> None:
    allowed = set(code_files.authored([*fix.edits, *fix.creates, *fix.deletes], root))
    for rel, edit in fix.edits.items():
        if rel not in allowed:
            continue
        target = root / rel
        target.write_text(edit(target.read_text(encoding="utf-8")), encoding="utf-8")
    for rel, text in fix.creates.items():
        if rel not in allowed:
            continue
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    for rel in fix.deletes:
        if rel not in allowed:
            continue
        (root / rel).unlink(missing_ok=True)


def _first_failure(commands: list[list[str]], runner: Runner, root: Path) -> str:
    return next((" ".join(argv) for argv in commands if runner(argv, root) != 0), "")


def _execute_fix(root: Path, fix: Fix, runner: Runner) -> str:
    failed = _first_failure(fix.commands, runner, root)
    if failed:
        return f"`{failed}` failed; nothing else was written"
    _write_files(root, fix)
    failed = _first_failure(fix.after, runner, root)
    return f"`{failed}` failed after the files were written" if failed else ""


def _apply_agent_docs_adoption(root: Path, *, yes: bool) -> Result:
    fix, notes = agents_adoption.proposal(root)
    if fix is None:
        return Result(applied=False, message="; ".join(notes) or "agent docs: nothing to adopt")
    diff = _diff(root, fix)
    if not yes:
        return Result(applied=False, diff=diff, message="dry run: nothing written")
    _write_files(root, fix)
    return Result(applied=True, diff=diff, message="adopted agent docs")


def apply(root: Path, row_id: str, *, yes: bool, env: Mapping[str, str], runner: Runner | None = None) -> Result:
    if row_id == agents_adoption.ID:
        return _apply_agent_docs_adoption(root, yes=yes)
    fixer = fix_of(row_id)
    if fixer is None:
        return Result(applied=False, message=f"{row_id}: no fix Blueprint can apply; the row's install text says what to do")
    producer = next(chk for chk in REGISTRY if chk.fix is not None and (chk.id == row_id or row_id in chk.fix_rows))
    skip = _VERIFIED_AT_THE_END | frozenset(chk.id for chk in REGISTRY if chk is not producer)
    row = next((r for r in run_audit(root, concern=producer.concern, env=dict(env), skip=skip).rows if r.id == row_id), None)
    if row is None or not row.verdict.is_bad:
        return Result(applied=False, message=f"{row_id}: nothing to apply, the row is not failing", satisfied=row is not None)
    fix = fixer(_context(root, env))
    if fix is None:
        return Result(applied=False, message=f"{row_id}: nothing to apply here")
    diff = _diff(root, fix)
    if not yes:
        return Result(applied=False, diff=diff, message="dry run: nothing written; rerun with --yes to apply")
    failure = _execute_fix(
        root,
        fix,
        runner if runner is not None else lambda argv, cwd: install_process.attached(argv, cwd=cwd, env=env).returncode,
    )
    return Result(applied=not failure, diff=diff, message=failure or "applied" + _left_over(root, env))


def _fix_of_row(row: Row, root: Path, env: Mapping[str, str]) -> Fix | None:
    fixer = fix_of(row.id) if row.verdict.is_bad and not gate_git.held_by_branch(row.evidence) else None
    return None if fixer is None else fixer(_context(root, env))


def preflight(root: Path, env: Mapping[str, str], row_ids: Sequence[str]) -> str:
    root = root.resolve()
    targets: set[str] = set()
    for row_id in row_ids:
        fixer = fix_of(row_id)
        fix = None if fixer is None else fixer(_context(root, env))
        if row_id == agents_adoption.ID:
            fix = agents_adoption.proposal(root)[0]
        if fix is not None:
            targets.update([*fix.edits, *fix.creates, *fix.deletes, *fix.command_files])
    if not targets:
        return ""
    changed = apply_transaction.changed_files(root)
    if changed is None:
        return "git cannot establish whether the row fix targets have uncommitted changes"
    if dirty := sorted((targets & changed.keys()) - node_setup.disposable_manifest(root, changed, env)):
        return f"uncommitted changes in files it would overwrite: {', '.join(dirty)}"
    approved = frozenset(p for p in env.get(protected.APPROVED_ENV, "").split(",") if p)
    if denied := protected.problems(sorted(targets), values.protected_paths(root), approved):
        return "; ".join(denied)
    for rel in sorted(targets):
        path = root / rel
        outside = not path.resolve().is_relative_to(root.resolve())
        linked = any(p.is_symlink() for p in (path, *path.parents) if p != root)
        if outside or linked:
            return f"refusing row fix through a symlink or outside the repository: {rel}"
        agents_docs.require_writable(root, rel)
        agents_docs.require_removable(root, rel)
    return ""


def write_files(root: Path, env: Mapping[str, str], rows: Sequence[Row]) -> frozenset[str]:
    done: set[str] = set()
    for row in rows:
        fix = _fix_of_row(row, root, env)
        if fix is None:
            continue
        _write_files(root, fix)
        done.update(code_files.authored([*fix.edits, *fix.creates, *fix.deletes], root))
    return frozenset(done)


def fixes(root: Path, env: Mapping[str, str], rows: Sequence[Row]) -> dict[str, str]:
    found: dict[str, str] = {}
    for row in rows:
        fix = _fix_of_row(row, root, env)
        if fix is not None:
            found[row.id] = _diff(root, fix)
    if adoption := agents_adoption.proposal(root)[0]:
        found[agents_adoption.ID] = _diff(root, adoption)
    return found
