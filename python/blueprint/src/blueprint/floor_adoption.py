from __future__ import annotations

import contextlib
import io
import json
import posixpath
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

import stream_proc

from blueprint import (
    adoption_moves,
    code_files,
    comment_ban,
    comment_sources,
    config,
    coverage_lint,
    escape_ledger,
    findings,
    findings_baseline,
    floor,
    floor_pins,
    parts_folder,
    pinned_render,
    python_cleanup,
    ratchet,
    shelf_sources,
    upgrade_steps,
)
from blueprint.concerns.gate import gate_input_names, gate_inputs, gate_ratchets, gate_shellcheck
from blueprint.concerns.layout import structure
from blueprint.concerns.python import marker_contracts, python_layout
from blueprint.config_at import git_lines
from blueprint.engine import ownership
from blueprint.floor import adopt, replaced
from blueprint.model import Context
from blueprint.names import canonical_name
from blueprint.profile import detect, load_state
from blueprint.stacks.node import coverage_floor_lock, discovery, gate_js, node_coverage, node_gate, node_lint
from blueprint.stacks.node.floor import javascript
from blueprint.stacks.node.tools import biome as biome_tool
from blueprint.stacks.node.tools import node_commands
from blueprint.tools import floor_ruff
from blueprint.tools import ruff as ruff_tool

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from datetime import date

_TIMEOUT = 1800.0
_BATCH = 400
_SHOWN = 2000
_ENGINE = "blueprint"
LABEL = "the rule floor's first adoption (replaced settings cut, comments stripped, safe fixes and format, frozen records)"
MODULES_LABEL = "declare modules for the adopted rule floor's code"
COVERAGE_LABEL = "measure changed coverage inputs and lock the measurable parts' floors"


@dataclass(frozen=True)
class Adopted:
    written: tuple[str, ...] = ()
    error: str = ""


def _strippable(repo: Path) -> bool:
    targets = comment_sources.code(repo)
    return any(hit.replacement is not None for hit in comment_ban.scan(repo, targets, records_published=True))


def _upgrading(repo: Path) -> bool:
    manifest = config.manifest(repo)
    if not manifest.is_file():
        return False
    data = tomllib.loads(manifest.read_text(encoding="utf-8"))
    return any(
        canonical_name(name) == _ENGINE and source.get("git") == shelf_sources.canonical_url() and _older(source.get("tag"))
        for name, source in shelf_sources.sources(data).items()
    )


def _older(tag: object) -> bool:
    return isinstance(tag, str) and tag != shelf_sources.snapshot_tag()


def due(repo: Path, today: date) -> bool:
    if (repo / findings.RECORD).is_file() or not _upgrading(repo):
        return False
    if code_files.code_files(repo) is None:
        return False
    return bool(floor.judged(repo, today).refused or adopt.pending(repo, today)) or _strippable(repo)


def _quiet(action: Callable[..., int | tuple[int, list[str]]], *args: object, **kwargs: object) -> tuple[int, str]:
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
        code = action(*args, **kwargs)
    return (code[0] if isinstance(code, tuple) else code), said.getvalue() + ("\n".join(code[1]) if isinstance(code, tuple) else "")


def root_ruff(repo: Path, today: date) -> list[str]:
    if not any(found.startswith(f"no {floor_ruff.NAME} config above") for found in floor.problems(repo, today)):
        return []
    if (repo / f".{floor_ruff.CONFIG}").exists():
        return []
    base = posixpath.join(parts_folder.FOLDER, floor_ruff.BASE)
    with (repo / floor_ruff.CONFIG).open("a", encoding="utf-8") as handle:
        if handle.tell():
            return []
        handle.write(f'extend = "{base}"\n')
    return [floor_ruff.CONFIG]


def _tool(repo: Path, argv: list[str]) -> None:
    stream_proc.completed(argv, cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT)


def _python_targets(repo: Path) -> list[str]:
    files = code_files.listed(repo, code_files.PYTHON) or []
    return [f for f in code_files.authored(files, repo) if (repo / f).is_file() and not floor.under(f, (parts_folder.FOLDER,))]


def remove_unused(repo: Path, today: date, env: Mapping[str, str]) -> str:
    if "PRE_COMMIT_TO_REF" not in env:
        findings.lower_samples(repo, today)
    files = _python_targets(repo)
    if not files:
        freeze_recipes(repo, env)
        return _freeze_node_coverage(repo, today, env)
    project = config.manifest(repo).parent
    files = [posixpath.relpath(repo / name, project) for name in files]
    context = coverage_lint.context(repo, env)
    reports = []
    for group in ruff_tool.groups(repo, project, files):
        for at in range(0, len(group), _BATCH):
            argv = ruff_tool.uv_run(
                str(project),
                ruff_tool.CHECK,
                "--no-cache",
                "--fix",
                "--no-unsafe-fixes",
                "--fixable",
                "RUF100",
                "--extend-select",
                "RUF100",
                "--exit-zero",
                "--quiet",
                "--no-force-exclude",
                "--output-format=json",
                *group[at : at + _BATCH],
            )
            done = context.run_fresh(*argv, timeout=_TIMEOUT, cwd=project, env=upgrade_steps.process_environment(env))
            if done is None:
                return f"the consumer's {floor_ruff.NAME} could not run in {project} (runner missing or timed out)"
            if done.returncode:
                return f"{floor_ruff.NAME} failed in {project}: {(done.stdout + done.stderr).strip()[-_SHOWN:]}"
            reports.append(findings.read_report(findings.RUFF, repo, project, done, findings.ruff_rows))
    found = findings.merged(findings.RUFF, reports)
    if found.failed or found.warnings:
        return found.failed or "\n".join(found.warnings)
    if not findings.lower(repo, found, today, _python_targets(repo)):
        return f"the rule floor record refuses to lower: {findings.RECORD}"
    error = _freeze(repo, today)
    if not error:
        freeze_sizes(repo, env)
        freeze_recipes(repo, env)
    return error or _freeze_node_coverage(repo, today, env)


def _freeze_node_coverage(repo: Path, today: date, env: Mapping[str, str]) -> str:
    if not node_coverage.pending(repo):
        return freeze_coverage(repo)
    if error := fix_javascript(repo) or _rebuild(repo) or _freeze(repo, today):
        return error
    return _finish_adoption(repo, env, []).error


def coverage_due(repo: Path) -> bool:
    return coverage_floor_lock.pending(repo)


def coverage_changed(repo: Path) -> bool:
    return coverage_floor_lock.inputs_changed(repo)


def freeze_coverage(repo: Path) -> str:
    if not coverage_due(repo):
        return ""
    code, said = _quiet(coverage_floor_lock.adopt, repo)
    if code:
        return f"the coverage floors cannot be locked: {said.strip()[-_SHOWN:]}"
    sys.stderr.write(said)
    return ""


def install_configuration_loaders(repo: Path) -> str:
    return _install_javascript([repo / folder for folder in node_gate.configuration_loader_folders(repo)])


def _install_javascript(folders: list[Path]) -> str:
    for where in folders:
        if not (where / node_commands.MODULES).is_dir() and (error := _ran(where, node_commands.INSTALL)):
            return error
    return ""


def fix_javascript(repo: Path) -> str:
    if error := _install_javascript([repo / folder for folder in node_gate.install_folders(repo)]):
        return error
    for part in node_gate.plans(repo):
        where = repo / part.folder
        if node_gate.biome_config(repo, part.folder):
            files = code_files.authored(node_lint.under_folder(repo, where), repo)
            targets = [
                posixpath.relpath(repo / file, where) for file in files if (repo / file).is_file() and not code_files.blueprint_owned(file)
            ]
            if targets:
                _tool(where, [*node_commands.EXEC, *biome_tool.WRITE.split(), *targets])
    if files := [f for f in code_files.authored(gate_js.loose(repo) or [], repo) if not code_files.blueprint_owned(f)]:
        with tempfile.TemporaryDirectory() as folder:
            config = {**javascript.biome_base(), "files": {"includes": ["**"]}}
            (Path(folder) / biome_tool.JSON).write_text(json.dumps(config), encoding="utf-8")
            _tool(repo, [*biome_tool.WRITE.split(), f"--config-path={folder}", *files])
    return ""


def _rebuild(repo: Path) -> str:
    built = [m for m in load_state(repo).modules if m.build and node_gate.lock_folder(repo, m.path) is not None]
    for module in built:
        if git_lines(repo, "ls-files", "-z", "--", module.build):
            continue
        changed = stream_proc.completed_text(
            ["git", "status", "--porcelain", "--", module.path], cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT
        )
        if changed.stdout.strip() and (error := _ran(repo / module.path, node_commands.BUILD)):
            return error
    return ""


def _ran(where: Path, argv: tuple[str, ...]) -> str:
    done = stream_proc.completed_text(list(argv), cwd=where, capture_output=True, check=False, timeout=_TIMEOUT)
    return "" if done.returncode == 0 else f"`{' '.join(argv)}` failed in {where.name}: {(done.stdout + done.stderr).strip()[-_SHOWN:]}"


def freeze_sizes(repo: Path, env: Mapping[str, str]) -> list[str]:
    context = coverage_lint.context(repo, env)
    sizes = structure.measure(context)
    own: dict[str, ratchet.Value] = {gate_input_names.ROW: gate_inputs.input_orphans(context)}
    if sizes:
        own[structure.ROW] = sizes
    own.update(node_gate.coverage_ratchets(repo))
    code, lines = ratchet.command(
        repo, config.state(repo)[0].ratchets, dict(env), lock_it=True, own=ratchet.Owned(own, gate_ratchets.base_measures(repo, env))
    )
    if code:
        sys.stderr.writelines(f"{line}\n" for line in lines)
    return [ratchet.RECORD]


def freeze_recipes(repo: Path, env: Mapping[str, str]) -> list[str]:
    fixed = gate_shellcheck.freeze(coverage_lint.context(repo, env))
    if fixed is None:
        return []
    for name, text in fixed.creates.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    for name, edit in fixed.edits.items():
        path = repo / name
        path.write_text(edit(path.read_text(encoding="utf-8")), encoding="utf-8")
    return [*fixed.creates, *fixed.edits]


def _freeze(repo: Path, today: date) -> str:
    code, said = _quiet(escape_ledger.command, repo, today, lock_it=True)
    return "" if not code else f"the silencer records refuse to lock: {said.strip()[:_SHOWN]}"


def _topmost(wanted: set[tuple[str, str]]) -> list[tuple[str, str]]:
    while True:
        kept = {
            (path, stack) for path, stack in wanted if not any(stack == other and path.startswith(f"{above}/") for above, other in wanted)
        }
        paths = sorted({path for path, _ in kept if path != "."})
        twins = {p for p in paths if any(q != p and posixpath.basename(q) == posixpath.basename(p) for q in paths)}
        if not twins:
            return sorted(kept)
        wanted = {(posixpath.dirname(p) or "." if p in twins else p, stack) for p, stack in kept}


def _home(repo: Path, rel: str, stack: str) -> str:
    folder = posixpath.dirname(rel) or "."
    if stack not in {code_files.PYTHON, code_files.NODE}:
        return folder
    name = node_commands.PROJECT if stack == code_files.NODE else config.manifest(repo).name
    above = (str(parent) for parent in PurePosixPath(rel).parents)
    return next((parent for parent in above if (repo / parent / name).is_file()), folder)


def package_markers(repo: Path, today: date, env: Mapping[str, str]) -> list[str]:
    context = Context(repo=repo, profile=detect(repo, load_state(repo, today)), env=dict(env))
    written = []
    for folder in python_layout.bare_folders(context)[1]:
        if not code_files.authored([f"{folder}/__init__.py"], repo):
            continue
        marker = repo / folder / "__init__.py"
        with marker.open("a", encoding="utf-8"):
            written.append(f"{folder}/__init__.py")
    return written


def _missing_modules(repo: Path, today: date) -> list[tuple[str, str]]:
    found = code_files.code_files(repo) or []
    modules = tuple((m.path, m.stack) for m in load_state(repo, today).modules)
    excepted = code_files.exceptions(repo, today)
    allowed = set(code_files.authored([f.path for f in found], repo))
    node_parts = {part.folder: part for part in discovery.parts(repo, load_state(repo, today).skip)}
    loose = [
        f
        for f in found
        if f.path in allowed
        and f.language != code_files.UNKNOWN
        and not code_files.owned(f, modules)
        and not excepted(f.path)
        and not (f.language == code_files.NODE and ownership.owner_from(f.path, node_parts.get) is not None)
    ]
    return _topmost({(_home(repo, f.path, f.language), f.language) for f in loose})


def modules_due(repo: Path, today: date) -> bool:
    missing = _missing_modules(repo, today)
    return bool(missing) and (
        any(stack == code_files.NODE and (repo / path / node_commands.PROJECT).is_file() for path, stack in missing)
        or (bool(config.state_files(repo)) and (repo / findings.RECORD).is_file() and not load_state(repo, today).modules)
    )


def declare_modules(repo: Path, today: date) -> list[str]:
    wanted = _missing_modules(repo, today)
    if not wanted:
        return []
    state = repo / config.STATE_FILE
    before = state.read_text(encoding="utf-8").rstrip() if state.is_file() else ""
    added = "".join(f'\n\n[[module]]\npath = {json.dumps(path)}\nstack = "{stack}"' for path, stack in wanted)
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(f"{before}{added}\n".lstrip(), encoding="utf-8")
    return [config.STATE_FILE]


def _progress(step: str) -> None:
    sys.stderr.write(f"adopt: {step} ...\n")
    sys.stderr.flush()


def run(repo: Path, today: date, env: Mapping[str, str]) -> Adopted:
    _progress("extend configs")
    written = adopt.write(repo, today)
    _progress("freeze initial escapes")
    if error := _freeze(repo, today):
        return Adopted(error=error)
    _progress("protect hidden files and samples")
    held = adoption_moves.protected(repo)
    _progress("drop replaced settings")
    written += replaced.drop(repo, today)
    _progress("lift exclusions")
    written += adoption_moves.lift_exclusions(repo)
    _progress("add root Ruff config")
    written += root_ruff(repo, today)
    _progress("declare modules")
    written += declare_modules(repo, today)
    _progress("add package markers")
    written += package_markers(repo, today, env)
    _progress("pin tools")
    pinned = floor_pins.write(repo, env)
    if pinned.error:
        return Adopted(error=pinned.error)
    written += pinned.written
    _progress("move descriptions")
    written += adoption_moves.describe_and_move(repo)
    _progress("strip comments")
    published = comment_ban.publishes_records(repo)
    written += comment_ban.fix(repo, comment_sources.code(repo), records_published=published)
    _progress("fix and format Python")
    try:
        python_cleanup.fix(repo, _python_targets(repo))
    except ValueError as exc:
        return Adopted(error=str(exc))
    _progress("fix and format JavaScript")
    if error := fix_javascript(repo):
        return Adopted(error=error)
    _progress("restore protected files")
    adoption_moves.restore(repo, held)
    written = [rel for rel in written if rel not in held]
    _progress("regenerate outputs")
    written += adoption_moves.regenerate(repo)
    _progress("drop dead hidden-file entries")
    written += adoption_moves.drop_dead_entries(repo)
    _progress("rebuild changed modules and freeze final escapes")
    if error := _rebuild(repo) or _freeze(repo, today):
        return Adopted(error=error)
    return _finish_adoption(repo, env, written)


def _finish_adoption(repo: Path, env: Mapping[str, str], written: list[str]) -> Adopted:
    _progress("freeze coverage floors")
    if error := freeze_coverage(repo):
        return Adopted(error=error)
    _progress("freeze sizes")
    written += freeze_sizes(repo, env)
    written += freeze_recipes(repo, env)
    _progress("freeze findings")
    code, said = _quiet(findings_baseline.baseline, repo, lock_it=True)
    if code:
        return Adopted(error=f"the rule floor record cannot be locked: {said.strip()[-_SHOWN:]}")
    return Adopted(tuple(sorted(set(written))))


def command(repo: Path, today: date, env: Mapping[str, str]) -> int:
    adopted = run(repo, today, env)
    if adopted.error:
        sys.stderr.write(f"adopt: {adopted.error}\n")
        return 1
    sys.stdout.write(f"adopt: {len(adopted.written)} files changed\n")
    return 0


def apply(repo: Path, env: Mapping[str, str], today: date) -> str:
    _progress("check package-marker contracts")
    sys.stdout.writelines(f"{line}\n" for line in marker_contracts.marker_breaks(repo, today, env))
    _progress("select pinned engine")
    argv = pinned_render.command(repo, "adopt")
    if argv is None:
        return run(repo, today, env).error
    _progress("start pinned engine and sync its environment")
    done = pinned_render.run_check(argv, cwd=repo, env=upgrade_steps.process_environment(env))
    return "" if done.code == 0 else done.stderr.strip()[-_SHOWN:] or f"adopt exit {done.code}"
