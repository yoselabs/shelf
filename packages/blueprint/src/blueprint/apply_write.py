"""The writes of `blueprint apply`, in order, and the one verification after the last of them (shelf-nbmm.161, .162, .165).

Legacy parts, shelf pins, files, row fixes, the pinned render; then the full audit once, the clean-clone check included. A stage that
fails before the row fixes puts every file back. Each stage's seconds go to the caller's ledger.
"""

from __future__ import annotations

import contextlib
import io
import sys
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from blueprint import apply as row_fixes
from blueprint import (
    apply_transaction,
    biome_format,
    coverage_lint,
    hidden_files_fix,
    import_sort,
    init,
    pinned_render,
    progress,
    receipt_record,
    reconcile,
    upgrade,
    verification,
)
from blueprint.concerns.stacks import shelf_renamed_imports
from blueprint.errors import BlueprintError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from blueprint.tools import Covered


@dataclass(frozen=True)
class Applied:
    """What `write_plan` did: the exit it asks for, whether any file was written (False: all put back), the red fresh-clone gate."""

    code: int
    written: bool
    gate_red: str = ""
    lint_open: str = ""  # the newly covered code is red or was not checked: the clause the closing line carries


def closing(applied: Applied, left: int) -> str:
    """The last line of an apply, always one of: nothing written, applied with nothing left, applied with N rows left (D18)."""
    if not applied.written:
        return "apply: nothing written"
    left += bool(applied.gate_red) + bool(applied.lint_open)
    if applied.code and not left:
        left = 1
    if not left:
        return "apply: applied, nothing left"
    why = f"; the fresh clone's gate is red: {applied.gate_red}" if applied.gate_red else ""
    why += f"; {applied.lint_open}" if applied.lint_open else ""
    return f"apply: applied, {left} rows left{why}"


def _run_fixes(repo: Path, env: Mapping[str, str], diffs: Mapping[str, str], said: list[str], noted: receipt_record.Recorder) -> int:
    """Run each row's install fix the plan listed; 1 at the first that was not made."""
    for row_id in diffs:
        fixed = row_fixes.apply(repo, row_id, yes=True, env=env)
        noted.mark(row_id)
        said.append(f"apply: {row_id}: {fixed.message}\n")
        if not fixed.applied:
            return 1
    return 0


def _write_stages(
    repo: Path, env: Mapping[str, str], taken: frozenset[str], ledger: dict[str, float], said: list[str], *, noted: receipt_record.Recorder
) -> int:
    """Legacy parts, shelf pins, files; each prints its progress line on stderr. 0, or the first non-zero exit. What it did goes to
    `said`, to be printed only when the apply holds."""
    err = sys.stderr
    with progress.stage("reconcile legacy parts", err, ledger):
        legacy = reconcile.remove(repo, list(reconcile.candidates(repo)))
    noted.mark("reconcile.legacy-parts")
    said.extend(f"apply: reconciled legacy part {name} (git HEAD keeps the old copy)\n" for name in legacy)
    pins = upgrade.pending(repo, env)
    published = False
    if isinstance(pins, tuple):  # first: the migration wants the manifests as committed, the file writes below edit them
        migrated = io.StringIO()
        with progress.stage("shelf pins", err, ledger), contextlib.redirect_stdout(migrated):
            moved = upgrade.command(repo, pins[0], as_json=False, no_git_check=False, env=env, verify=verification.skipped)
        noted.mark("upgrade.shelf-pins")
        if moved:
            return moved
        said.append(migrated.getvalue())  # its "wrote ..." lines are true only if the whole apply holds
        published = True
    with progress.stage("write files", err, ledger):
        written = init.write_plan(repo, env, taken, None)
    noted.mark("init.write-files")
    if isinstance(written, int):
        return written
    if written:
        said.append(f"apply: wrote {', '.join(written)}\n")
    elif not published and not legacy:
        said.append("apply: wrote nothing\n")
    return 0


def _render_pinned(repo: Path, env: Mapping[str, str], ledger: dict[str, float], said: list[str], noted: receipt_record.Recorder) -> int:
    """The last write: the render of the blueprint the repo pins. 0, or 1 with the command to run by hand."""
    try:
        with progress.stage("render with the pinned blueprint", sys.stderr, ledger):
            ran = pinned_render.run(repo, env)
    except BlueprintError as error:
        sys.stderr.write(f"apply: the pinned blueprint could not render: {error}\n")
        return 1
    noted.mark("render.pinned-blueprint")
    if ran is not None:
        said.append(f"apply: rendered with the pinned blueprint (`{' '.join(ran)}`)\n")
    return 0


def _verify_once(repo: Path, env: Mapping[str, str], ledger: dict[str, float], said: list[str]) -> tuple[int, str]:
    """The one verification: the full audit of the finished repo, its clean-clone gate run once on the working tree. Red rows are the
    report (the bare report that follows sets the exit), except a red gate in the fresh clone, which fails the apply (D18).
    (0, why the gate is red or ""), or (1, "") when the audit itself could not run."""
    try:
        with progress.stage("verify", sys.stderr, ledger):
            found = verification.once(repo, env)
    except BlueprintError as error:
        sys.stderr.write(f"apply: verification could not run: {error}\n")
        return 1, ""
    said.append(
        f"apply: {verification.summary(found)}\n"
        f"apply: failing rows after verification: {verification.failing_rows(found)}\n"
        f"apply: audit-only rows failing (the bare plan does not run these; `blueprint --audit` lists them): "
        f"{verification.audit_only_failing_rows(found)}\n"
    )
    if clone := verification.clone_line(found):
        said.append(f"apply: verify: {clone}")
    return 0, verification.red_gate(found)


def _lint_covered(repo: Path, env: Mapping[str, str], covered: tuple[Covered, ...], said: list[str]) -> str:
    """The lint of what the row fixes newly covered, once, after the last write; its text goes to `said`, the closing clause returned."""
    if not covered:
        return ""
    found = coverage_lint.check(coverage_lint.context(repo, env), covered, date.today())  # noqa: DTZ011 -- the owner's calendar day
    said.append(found.text + "\n")
    return found.note


def _format_written(
    repo: Path, env: Mapping[str, str], written: tuple[Covered, ...], said: list[str], noted: receipt_record.Recorder
) -> str:
    """The repo's Biome formats the config files the fix wrote; the closing clause when it could not (empty otherwise)."""
    if not written:
        return ""
    lines, note = biome_format.settle(coverage_lint.context(repo, env), written)
    said.extend(f"{line}\n" for line in lines)
    noted.mark("stack.hidden-files")  # Biome's bytes are the ones on disk: the receipt hashes them
    return note


def _sort_moved(repo: Path, env: Mapping[str, str], moved: tuple[str, ...], said: list[str], noted: receipt_record.Recorder) -> str:
    """The repo's ruff sorts the imports of the files the rename rewrote; the card (empty when done) when it could not."""
    if not moved:
        return ""
    lines, card = import_sort.sort(coverage_lint.context(repo, env), moved)
    said.extend(f"{line}\n" for line in lines)
    noted.mark(shelf_renamed_imports.AUTO_ROW)  # ruff's bytes are the ones on disk: the receipt hashes them
    return card


def write_plan(repo: Path, env: Mapping[str, str], taken: frozenset[str], diffs: Mapping[str, str], ledger: dict[str, float]) -> Applied:
    """The writes of a plan, then one verification. The exit is 0, or the first non-zero; a red fresh-clone gate makes it 1.

    One transaction: a failed stage puts every file back as it was. A row fix that fails keeps what the stages before it wrote, as it
    always did; its own message says so. A failed apply says only what failed and that it is back, never what it had done
    (shelf-nbmm.166). The pinned render runs even then, so what is written agrees with the pin. The verification runs once, after
    the last write, so it judges what the owner is left with.
    """
    held = apply_transaction.Transaction.begin(repo)
    said: list[str] = []
    noted = receipt_record.Recorder.begin(repo)
    try:
        if failed := _write_stages(repo, env, taken, ledger, said, noted=noted):
            held.restore()
            return Applied(failed, written=False)
        covered = tuple(hidden_files_fix.covered(repo)) if "stack.hidden-files" in diffs else ()  # read before the fix writes
        configs = tuple(hidden_files_fix.written_configs(repo)) if "stack.hidden-files" in diffs else ()
        moved = tuple(shelf_renamed_imports.edits(coverage_lint.context(repo, env))) if shelf_renamed_imports.AUTO_ROW in diffs else ()
        with progress.stage("row fixes", sys.stderr, ledger):
            fixes = _run_fixes(repo, env, diffs, said, noted)
            if unsorted := "" if fixes else _sort_moved(repo, env, moved, said, noted):
                sys.stderr.write(f"apply: {unsorted}\n")
                held.restore()
                return Applied(1, written=False)
            format_open = "" if fixes else _format_written(repo, env, configs, said, noted)
            lint_open = "; ".join(n for n in (format_open, _lint_covered(repo, env, covered, said)) if n)
        if rendered := _render_pinned(repo, env, ledger, said, noted):
            held.restore()
            return Applied(rendered, written=False)
        noted.finish()  # before the verification: it judges the repo the owner is left with, the receipt included
        if wrong := noted.disagreeing():
            sys.stderr.write(f"apply: the receipt does not match the bytes on disk for {', '.join(wrong)}; nothing is kept\n")
            held.restore()
            return Applied(1, written=False)
        unverified, red = _verify_once(repo, env, ledger, said)
        if unverified:
            held.restore()
            return Applied(unverified, written=False)
    except BaseException:
        held.restore()
        raise
    sys.stdout.write("".join(said))
    return Applied(fixes or int(bool(red or lint_open)), written=True, gate_red=red, lint_open=lint_open)
