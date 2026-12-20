"""The writes of `blueprint apply`, in order, and the one verification after the last of them (shelf-nbmm.161, .162, .165).

Legacy parts, shelf pins, files, row fixes, the pinned render; then the full audit once, the clean-clone check included. A stage that
fails before the row fixes puts every file back. Each stage's seconds go to the caller's ledger.
"""

from __future__ import annotations

import contextlib
import io
import sys
from typing import TYPE_CHECKING

from blueprint import apply as row_fixes
from blueprint import apply_transaction, init, pinned_render, progress, receipt_record, reconcile, upgrade, verification
from blueprint.errors import BlueprintError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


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


def _verify_once(repo: Path, env: Mapping[str, str], ledger: dict[str, float], said: list[str]) -> int:
    """The one verification: the full audit of the finished repo. Red rows are the report, not a failure of the apply (the bare
    report that follows sets the exit); 0, or 1 when the audit itself could not run."""
    try:
        with progress.stage("verify", sys.stderr, ledger):
            found = verification.once(repo, env)
    except BlueprintError as error:
        sys.stderr.write(f"apply: verification could not run: {error}\n")
        return 1
    said.append(
        f"apply: {verification.summary(found)}\n"
        f"apply: failing rows after verification: {verification.failing_rows(found)}\n"
        f"apply: audit-only rows failing (the bare plan does not run these; `blueprint --audit` lists them): "
        f"{verification.audit_only_failing_rows(found)}\n"
    )
    if clone := verification.clone_line(found):
        said.append(f"apply: verify: {clone}")
    return 0


def write_plan(repo: Path, env: Mapping[str, str], taken: frozenset[str], diffs: Mapping[str, str], ledger: dict[str, float]) -> int:
    """The writes of a plan, then one verification. 0, or the first non-zero exit.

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
            return failed
        with progress.stage("row fixes", sys.stderr, ledger):
            fixes = _run_fixes(repo, env, diffs, said, noted)
        if rendered := _render_pinned(repo, env, ledger, said, noted):
            held.restore()
            return rendered
        noted.finish()  # before the verification: it judges the repo the owner is left with, the receipt included
        if unverified := _verify_once(repo, env, ledger, said):
            held.restore()
            return unverified
    except BaseException:
        held.restore()
        raise
    sys.stdout.write("".join(said))
    return fixes
