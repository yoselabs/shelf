from __future__ import annotations

import contextlib
import io
import sys
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from blueprint import (
    allow_cleanup,
    apply_transaction,
    approvals,
    compose_pins,
    coverage_lint,
    escape_ledger,
    floor_adoption,
    floor_pins,
    gate_dependencies,
    gate_graph,
    hidden_files_fix,
    image_apply,
    images_gate,
    import_sort,
    init,
    pinned_render,
    progress,
    receipt_record,
    reconcile,
    setting_record,
    source_paths,
    upgrade,
    verification,
    waiver_cleanup,
)
from blueprint import apply as row_fixes
from blueprint.concerns.gate import gate_input_names
from blueprint.concerns.stacks import shelf_renamed_imports
from blueprint.errors import BlueprintError
from blueprint.stacks.node import biome_format
from blueprint.stacks.node.design_rules import node_design
from blueprint.stacks.node.tools import biome as biome_tool
from blueprint.tools import Covered

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping
    from pathlib import Path

    from blueprint.model import Context


@dataclass(frozen=True)
class Applied:
    code: int
    written: bool
    gate_red: str = ""
    lint_open: str = ""
    env: Mapping[str, str] | None = None


@dataclass(frozen=True)
class Changes:
    diffs: Mapping[str, str]
    deletions: tuple[waiver_cleanup.Deletion, ...] = ()
    allows: tuple[waiver_cleanup.Deletion, ...] = ()


def closing(applied: Applied, left: int) -> str:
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
    for row_id in diffs:
        fixed = row_fixes.apply(repo, row_id, yes=True, env=env)
        noted.mark(row_id)
        said.append(f"apply: {row_id}: {fixed.message}\n")
        if fixed.applied and any(
            record in fixed.diff for record in (setting_record.PATH, source_paths.RECORD, escape_ledger.PROGRAMS.record)
        ):
            said.append(f"{fixed.diff}\n")
        if not fixed.applied and not fixed.satisfied:
            return 1
    return 0


def _write_stages(
    repo: Path, env: Mapping[str, str], taken: frozenset[str], ledger: dict[str, float], said: list[str], *, noted: receipt_record.Recorder
) -> int:
    err = sys.stderr
    with progress.stage("reconcile legacy parts", err, ledger):
        legacy = reconcile.remove(repo, list(reconcile.candidates(repo)))
    noted.mark("reconcile.legacy-parts")
    said.extend(f"apply: reconciled legacy part {name} (git HEAD keeps the old copy)\n" for name in legacy)
    pins = upgrade.pending(repo, env)
    published = False
    if isinstance(pins, tuple):
        migrated = io.StringIO()
        with progress.stage("shelf pins", err, ledger), contextlib.redirect_stdout(migrated):
            moved = upgrade.command(repo, pins[0], as_json=False, no_git_check=False, env=env, verify=verification.skipped)
        noted.mark("upgrade.shelf-pins")
        if moved:
            return moved
        said.append(migrated.getvalue())
        published = True
    with progress.stage("install Node configuration loaders", err, ledger):
        if error := floor_adoption.install_configuration_loaders(repo):
            said.append(error + "\n")
            return 1
    with progress.stage("write files", err, ledger):
        written = init.write_plan(repo, env, taken, None)
    noted.mark("init.write-files")
    if isinstance(written, int):
        return written
    if written:
        said.append(f"apply: wrote {', '.join(written)}\n")
    elif not published and not legacy:
        said.append("apply: wrote nothing\n")
    image_tools = floor_pins.write_compose(repo, env)
    if image_tools.error:
        said.append(image_tools.error + "\n")
        return 1
    noted.mark("images.tool-pins")
    said.append(image_apply.run(repo, approvals.local_today()) + "\n")
    noted.mark("images.safety")
    return 0


def _render_pinned(repo: Path, env: Mapping[str, str], ledger: dict[str, float], said: list[str], noted: receipt_record.Recorder) -> int:
    try:
        with progress.stage("render with the pinned blueprint", sys.stderr, ledger):
            ran = pinned_render.run(repo, env)
    except BlueprintError as error:
        sys.stderr.write(f"apply: the pinned blueprint could not render: {error}\n")
        return 1
    noted.mark("render.pinned-blueprint")
    if ran is not None:
        said.append(f"apply: rendered with the pinned blueprint (`{' '.join(ran)}`)\n")
    gate = gate_graph.load(coverage_lint.context(repo, env))
    if gate is not None and gate.unread:
        sys.stderr.write(f"apply: rendered justfile cannot be read: {gate.unread}\n")
        return 1
    fixed = row_fixes.apply(repo, gate_input_names.ROW, yes=True, env=env)
    if fixed.applied:
        noted.mark(gate_input_names.ROW)
        said.append(f"apply: {gate_input_names.ROW}: {fixed.message}\n")
    return 0


def _verify_once(repo: Path, env: Mapping[str, str], ledger: dict[str, float], said: list[str]) -> tuple[int, str]:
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
    if not covered:
        return ""
    found = coverage_lint.check(coverage_lint.context(repo, env), covered, date.today())  # noqa: DTZ011
    said.append(found.text + "\n")
    return found.note


def _format_written(
    repo: Path, env: Mapping[str, str], written: tuple[Covered, ...], said: list[str], noted: receipt_record.Recorder
) -> str:
    if not written:
        return ""
    lines, note = biome_format.settle(coverage_lint.context(repo, env), written)
    said.extend(f"{line}\n" for line in lines)
    noted.mark("stack.hidden-files")
    return note


def _sort_moved(repo: Path, env: Mapping[str, str], moved: tuple[str, ...], said: list[str], noted: receipt_record.Recorder) -> str:
    if not moved:
        return ""
    lines, card = import_sort.sort(coverage_lint.context(repo, env), moved)
    said.extend(f"{line}\n" for line in lines)
    noted.mark(shelf_renamed_imports.AUTO_ROW)
    return card


def _adopt_floor(repo: Path, env: Mapping[str, str], ledger: dict[str, float], said: list[str]) -> int:
    with progress.stage("adopt the rule floor", sys.stderr, ledger):
        error = floor_adoption.apply(repo, env, approvals.local_today())
    if error:
        sys.stderr.write(f"apply: {error}\n")
        return 1
    said.append("apply: adopted the rule floor\n")
    return 0


def _clean_floor(repo: Path, env: Mapping[str, str], ledger: dict[str, float], noted: receipt_record.Recorder) -> int:
    with progress.stage("remove unused directives", sys.stderr, ledger):
        error = floor_adoption.remove_unused(repo, approvals.local_today(), env)
    if error:
        sys.stderr.write(f"apply: {error}\n")
        return 1
    noted.mark("floor.remove-unused-directives")
    return 0


def _coverage_floor_adoption(repo: Path, ledger: dict[str, float]) -> int:
    with progress.stage("measure coverage", sys.stderr, ledger):
        error = floor_adoption.freeze_coverage(repo)
    if error:
        sys.stderr.write(f"apply: {error}\n")
    return int(bool(error))


def finish_writes(
    ctx: Context,
    changes: Changes,
    noted: receipt_record.Recorder,
    said: list[str],
    *,
    format_compose: Callable[[Context, Iterable[str]], str] = images_gate.format_written,
) -> int:
    repo = ctx.repo
    listed = ctx.listing()
    if listed is None:
        sys.stderr.write("apply: git cannot list Compose files for formatting\n")
        return 1
    composes = {name for name in listed.tracked if compose_pins.COMPOSE.search(name)}
    newly_formatted = frozenset(composes - noted.touched)
    if error := format_compose(ctx, sorted(composes | noted.touched)):
        sys.stderr.write(f"apply: {error}\n")
        return 1
    noted.mark("images.format", newly_formatted)
    noted.mark("waivers.delete-unused", waiver_cleanup.write(repo, changes.deletions))
    noted.mark("hidden-files.delete-redundant", allow_cleanup.write(repo, changes.allows))
    said.extend(f"apply: {step}\n" for deletion in (*changes.deletions, *changes.allows) for step in deletion.steps)
    noted.absorb()
    noted.finish()
    if wrong := noted.disagreeing():
        sys.stderr.write(f"apply: the receipt does not match the bytes on disk for {', '.join(wrong)}; nothing is kept\n")
        return 1
    return 0


def write_plan(
    repo: Path,
    env: Mapping[str, str],
    taken: frozenset[str],
    changes: Changes,
    ledger: dict[str, float],
) -> Applied:
    held = apply_transaction.Transaction.begin(repo)
    first_setup = gate_dependencies.fresh(repo)
    configs = (Covered(biome_tool.NAME, ".", (".",)),) if gate_dependencies.starter_files(repo) else ()
    said: list[str] = []
    adopting = floor_adoption.due(repo, approvals.local_today())
    upgrading = isinstance(upgrade.pending(repo, env), tuple)
    noted = receipt_record.Recorder.begin(repo)
    try:
        if failed := _write_stages(repo, env, taken, ledger, said, noted=noted):
            held.restore()
            return Applied(failed, written=False)
        env = gate_dependencies.environment(repo, env, first_setup=first_setup)
        covered = tuple(hidden_files_fix.covered(repo)) if "stack.hidden-files" in changes.diffs else ()
        configs = configs or (tuple(hidden_files_fix.written_configs(repo)) if "stack.hidden-files" in changes.diffs else ())
        moved = (
            tuple(shelf_renamed_imports.edits(coverage_lint.context(repo, env))) if shelf_renamed_imports.AUTO_ROW in changes.diffs else ()
        )
        with progress.stage("row fixes", sys.stderr, ledger):
            fixes = _run_fixes(repo, env, changes.diffs, said, noted)
            if unsorted := "" if fixes else _sort_moved(repo, env, moved, said, noted):
                sys.stderr.write(f"apply: {unsorted}\n")
                held.restore()
                return Applied(1, written=False)
            format_open = "" if fixes else _format_written(repo, env, configs, said, noted)
            lint_open = "; ".join(n for n in (format_open, _lint_covered(repo, env, covered, said)) if n)
        if rendered := (
            _render_pinned(repo, env, ledger, said, noted)
            or (adopting and _adopt_floor(repo, env, ledger, said))
            or (upgrading and not adopting and _clean_floor(repo, env, ledger, noted))
            or (not adopting and not upgrading and floor_adoption.coverage_due(repo) and _coverage_floor_adoption(repo, ledger))
            or node_design.adopt(repo)
            or finish_writes(coverage_lint.context(repo, env), changes, noted, said)
        ):
            held.restore()
            return Applied(rendered, written=False)
        unverified, red = _verify_once(repo, env, ledger, said)
        if unverified:
            held.restore()
            return Applied(unverified, written=False)
    except BaseException:
        held.restore()
        raise
    sys.stdout.write("".join(said))
    return Applied(fixes or int(bool(red or lint_open)), written=True, gate_red=red, lint_open=lint_open, env=env)
