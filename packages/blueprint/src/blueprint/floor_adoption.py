from __future__ import annotations

import contextlib
import io
import json
import posixpath
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import (
    code_files,
    comment_ban,
    config,
    escape_ledger,
    findings,
    findings_baseline,
    floor,
    floor_pins,
    gate_js,
    node_gate,
    parts_folder,
    pinned_render,
    shelf_sources,
    toolchain,
    upgrade_steps,
)
from blueprint.floor import adopt, javascript, replaced
from blueprint.names import canonical_name
from blueprint.profile import load_state
from blueprint.stack_manifests import python_stack_folder
from blueprint.tools import biome as biome_tool
from blueprint.tools import floor_ruff

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import date

_TIMEOUT = 1800.0
_ROOT_RUFF = "ruff.toml"
_BATCH = 400
_SHOWN = 2000
_ENGINE = "blueprint"
_INSTALL = ("pnpm", "install", "--frozen-lockfile")
_BUILD = ("pnpm", "run", "build")
LABEL = "the rule floor's first adoption (replaced settings cut, comments stripped, safe fixes and format, frozen records)"


@dataclass(frozen=True)
class Adopted:
    written: tuple[str, ...] = ()
    error: str = ""


def _strippable(repo: Path) -> bool:
    targets = comment_ban.code(repo)
    return any(hit.replacement is not None for hit in comment_ban.scan(repo, targets))


def _upgrading(repo: Path) -> bool:
    manifest = repo / python_stack_folder(repo) / "pyproject.toml"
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
    if code_files.listed(repo, (*code_files.PYTHON, *code_files.NODE)) is None:
        return False
    return bool(floor.judged(repo, today).refused or adopt.pending(repo, today)) or _strippable(repo)


def _quiet(action: object, *args: object, **kwargs: object) -> tuple[int, str]:
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
        code = action(*args, **kwargs)
    return (code[0] if isinstance(code, tuple) else code), said.getvalue() + ("\n".join(code[1]) if isinstance(code, tuple) else "")


def root_ruff(repo: Path, today: date) -> list[str]:
    if not any(found.startswith(f"no {floor_ruff.NAME} config above") for found in floor.problems(repo, today)):
        return []
    if (repo / _ROOT_RUFF).exists() or (repo / f".{_ROOT_RUFF}").exists():
        return []
    base = posixpath.join(parts_folder.FOLDER, floor_ruff.BASE)
    (repo / _ROOT_RUFF).write_text(f'extend = "{base}"\n', encoding="utf-8")
    return [_ROOT_RUFF]


def _tool(repo: Path, argv: list[str]) -> None:
    subprocess.run(argv, cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT)


def _python_fixes(repo: Path) -> None:
    files = code_files.listed(repo, code_files.PYTHON) or []
    files = [f for f in files if (repo / f).is_file() and not floor.under(f, (parts_folder.FOLDER,))]
    ruff = [*toolchain.for_stack(floor_ruff.STACK).argv(floor_ruff.NAME, repo)]
    for at in range(0, len(files), _BATCH):
        batch = files[at : at + _BATCH]
        _tool(repo, [*ruff, "check", "--fix", "--exit-zero", "--quiet", "--no-force-exclude", *batch])
        _tool(repo, [*ruff, "format", "--no-force-exclude", "--quiet", *batch])


def _node_projects(repo: Path) -> list[Path]:
    return [repo / folder for folder in node_gate.install_folders(repo)]


def _biome_fixes(repo: Path) -> str:
    for where in _node_projects(repo):
        if not (where / "node_modules").is_dir() and (error := _checked(where, _INSTALL)):
            return error
        if any((where / name).is_file() for name in biome_tool.FILES):
            _tool(where, ["pnpm", "exec", *biome_tool.WRITE.split(), "."])
    if files := gate_js.loose(repo):
        with tempfile.TemporaryDirectory() as folder:
            config = {**javascript.biome_base(), "files": {"includes": ["**"]}}
            (Path(folder) / biome_tool.JSON).write_text(json.dumps(config), encoding="utf-8")
            _tool(repo, [*biome_tool.WRITE.split(), f"--config-path={folder}", *files])
    return ""


def _rebuild(repo: Path) -> str:
    built = [m for m in load_state(repo).modules if m.build and m.path in node_gate.install_folders(repo)]
    for module in built:
        changed = subprocess.run(
            ["git", "status", "--porcelain", "--", module.path], cwd=repo, capture_output=True, text=True, check=False, timeout=_TIMEOUT
        )
        if changed.stdout.strip() and (error := _checked(repo / module.path, _BUILD)):
            return error
    return ""


def _checked(where: Path, argv: tuple[str, ...]) -> str:
    done = subprocess.run(list(argv), cwd=where, capture_output=True, text=True, check=False, timeout=_TIMEOUT)
    return "" if done.returncode == 0 else f"`{' '.join(argv)}` failed in {where.name}: {(done.stdout + done.stderr).strip()[-_SHOWN:]}"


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


def declare_modules(repo: Path, today: date) -> list[str]:
    found = code_files.code_files(repo) or []
    modules = tuple((m.path, m.stack) for m in load_state(repo, today).modules)
    excepted = code_files.exceptions(repo, today)
    loose = [f for f in found if f.language != code_files.UNKNOWN and not code_files.owned(f, modules) and not excepted(f.path)]
    wanted = _topmost({(posixpath.dirname(f.path) or ".", f.language) for f in loose})
    if not wanted:
        return []
    state = repo / config.STATE_FILE
    before = state.read_text(encoding="utf-8").rstrip() if state.is_file() else ""
    added = "".join(f'\n\n[[module]]\npath = {json.dumps(path)}\nstack = "{stack}"' for path, stack in wanted)
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(f"{before}{added}\n".lstrip(), encoding="utf-8")
    return [config.STATE_FILE]


def run(repo: Path, today: date, env: Mapping[str, str]) -> Adopted:
    written = adopt.write(repo, today)
    if error := _freeze(repo, today):
        return Adopted(error=error)
    written += replaced.drop(repo, today)
    written += root_ruff(repo, today)
    written += declare_modules(repo, today)
    pinned = floor_pins.write(repo, env)
    if pinned.error:
        return Adopted(error=pinned.error)
    written += pinned.written
    silent = comment_ban.publishes_no_records(repo)
    written += comment_ban.fix(repo, comment_ban.code(repo), unpublished_records=silent)
    _python_fixes(repo)
    if error := _biome_fixes(repo) or _rebuild(repo):
        return Adopted(error=error)
    if error := _freeze(repo, today):
        return Adopted(error=error)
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
    argv = pinned_render.command(repo, "adopt")
    if argv is None:
        return run(repo, today, env).error
    done = pinned_render.run_check(argv, cwd=repo, env=upgrade_steps.process_environment(env))
    return "" if done.code == 0 else done.stderr.strip()[-_SHOWN:] or f"adopt exit {done.code}"
