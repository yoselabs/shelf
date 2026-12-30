from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tomllib
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from blueprint import (
    agents_block,
    agents_docs,
    config,
    floor,
    floor_adoption,
    floor_pins,
    gate_dependencies,
    hook_config,
    init_hooks,
    initial_setup,
    install_process,
    node_gate,
    parts_folder,
    pinned_render,
    preset,
    pyproject_shape,
    render,
    shelf_sources,
    values,
)
from blueprint import initial_tracker as initial_beads
from blueprint.approvals import local_today
from blueprint.concerns.mise import tool_pins
from blueprint.concerns.node import setup as node_setup
from blueprint.concerns.python import marker_contracts
from blueprint.concerns.stacks.profile_data import load_profiles, profile_for
from blueprint.design_rules import node_design
from blueprint.floor import adopt
from blueprint.model import Context, toml_table, without_git_location
from blueprint.model_walk import walk_cache
from blueprint.profile import detect, load_state
from blueprint.protected import APPROVED_ENV
from blueprint.stack_manifests import python_stack_folder
from blueprint.tools import floor_biome, floor_tsc, node_dependencies, pin_project
from blueprint.tools import mise as mise_tool
from blueprint.tools import ruff as ruff_tool
from blueprint.tools.pyrefly import FILE as PYREFLY_FILE

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.config import SettingsConfig
    from blueprint.model import Profile
    from blueprint.profile import State

_installed_version = tool_pins.installed_version

RECIPES = init_hooks.RECIPES
RECIPE_TARGETS = {
    "dotnet": (("check_coverage.py", "tools/check_coverage.py"),),
    "godot": (("check_godot.py", "tools/check_godot.py"), ("godot-test.just", "tools/godot-test.just")),
    "unity": (("unity_integrity.py", "tools/unity_integrity.py"),),
}
_PYTHON = {"python-uv", "python"}
_EXTENDS = "the rule floor's extends lines in the linter and type checker configs"


def _profiled(stack: str) -> bool:
    return profile_for(stack, load_profiles()) is not None


def _out(text: str) -> None:
    sys.stdout.write(text + "\n")


def _tables(repo: Path) -> tuple[dict[str, object], bool]:
    try:
        return pyproject_shape.read(repo / "pyproject.toml"), True
    except (OSError, tomllib.TOMLDecodeError):
        return {}, False


def _read_pyproject(repo: Path) -> None:
    _tables(repo)


def _preset_text(repo: Path) -> tuple[str, list[str]]:
    data, ok = _tables(repo)
    if not ok:
        return "", []
    reference = tomllib.loads(preset.REFERENCE.read_text(encoding="utf-8"))
    tool = toml_table(data, "tool")
    chunks: dict[str, str] = {}
    if "ruff" not in tool and not any((repo / n).is_file() for n in ruff_tool.FILES[:2]):
        chunks["tool.ruff"] = f'[tool.ruff]\nextend = "{parts_folder.FOLDER}/{floor.RUFF_BASE}"\n'
    if "pyrefly" not in tool and not (repo / PYREFLY_FILE).is_file():
        chunks["tool.pyrefly"] = f'[tool.pyrefly]\nextends = "{parts_folder.FOLDER}/{floor.PYREFLY_BASE}"\n'
    if "shelf-size" not in tool:
        caps = "".join(f"{k} = {v}\n" for k, v in reference["shelf-size"].items())
        chunks["tool.shelf-size"] = f"[tool.shelf-size]\n{caps}"
    return "\n".join(chunks.values()), list(chunks)


def _planned_preset(repo: Path) -> tuple[str, list[str]]:
    text, names = _preset_text(repo)
    if not names:
        return "", []
    planned = (repo / "pyproject.toml").read_text(encoding="utf-8").rstrip("\n") + "\n\n" + text
    try:
        tomllib.loads(planned)
    except tomllib.TOMLDecodeError:
        return "", []
    return planned, names


def _launch(argv: list[str], repo: Path, env: Mapping[str, str]) -> str | None:
    try:
        done = install_process.capture(argv, cwd=repo, env=env)
    except subprocess.TimeoutExpired:
        return f"timed out after {install_process.LIMIT}s"
    return None if done.returncode == 0 else done.stderr.strip()


def _hook_config_missing(repo: Path) -> bool:
    return not (repo / hook_config.MOVED).is_file() and not (repo / hook_config.ROOT).is_file()


def _write_hooks(repo: Path, env: Mapping[str, str], starter: Mapping[str, str], *, commands: bool) -> list[str]:
    changed: list[str] = []
    if _hook_config_missing(repo):
        (repo / hook_config.MOVED).parent.mkdir(parents=True, exist_ok=True)
        (repo / hook_config.MOVED).write_text(hook_config.recipe_text(repo), encoding="utf-8")
        changed.append(hook_config.MOVED)
    if commands and shutil.which("prek", path=env.get("PATH")) is not None and changed:
        changed.append(_hook_install_result(repo, env))
    if starter:
        path = repo / hook_config.MOVED
        path.write_text(path.read_text() + node_setup.HOOKS, encoding="utf-8")
    return changed


def _hook_install_result(repo: Path, env: Mapping[str, str]) -> str:
    try:
        location = init_hooks.hooks_directory(repo, env)
    except ValueError as exc:
        return f"git hooks FAILED: {exc}"
    if isinstance(location, str):
        return f"git hooks: {location}"
    failed = _launch(["prek", "install", "-c", hook_config.MOVED], repo, without_git_location(env))
    return f"git hooks ({hook_config.MOVED_INSTALL})" if failed is None else f"git hooks FAILED: {failed}"


def _recipes_missing(repo: Path, names: tuple[str, ...]) -> list[tuple[str, str]]:
    return [(src, dst) for name in names for src, dst in RECIPE_TARGETS.get(name, ()) if not (repo / dst).exists()]


def _write_recipes(repo: Path, names: tuple[str, ...]) -> list[str]:
    for src, dst in (missing := _recipes_missing(repo, names)):
        (repo / dst).parent.mkdir(parents=True, exist_ok=True)
        (repo / dst).write_text((RECIPES / src).read_text(encoding="utf-8"), encoding="utf-8")
    return [dst for _, dst in missing]


def _kinds(profile: Profile) -> tuple[str, ...]:
    return (*profile.stacks, *(name for name, _ in profile.frameworks))


def _mise_needed(repo: Path, profile: Profile, env: Mapping[str, str]) -> dict[str, str]:
    needed = tool_pins.needed(Context(repo=repo, profile=profile, env=dict(env)))
    if _initial_setup(repo, profile):
        needed.update(dict.fromkeys(initial_setup.INITIAL_TOOLS, "the initial gate"))
        if node_setup.eligible(repo):
            needed.update(dict.fromkeys((*node_dependencies.pins(), "just", "biome", floor_tsc.PACKAGE), "the initial Node gate"))
    return needed


def _initial_setup(repo: Path, profile: Profile) -> bool:
    return bool(_PYTHON & set(profile.stacks) or node_setup.eligible(repo)) and gate_dependencies.fresh(repo)


def _write_mise(repo: Path, profile: Profile, env: Mapping[str, str], *, commands: bool, hooks: bool) -> list[str]:
    needed = _mise_needed(repo, profile, env)
    fresh = _initial_setup(repo, profile)
    if hooks and fresh:
        needed["prek"] = "the initial hooks"
    if fresh:
        needed["bd"] = "the initial local task tracker"
    defaults = {
        **initial_setup.PINS,
        **node_dependencies.pins(),
        "biome": floor_biome.VERSION,
        floor_tsc.PACKAGE: "7.1.2",
    }
    lines = [
        (initial_setup.pin(tool, version) if fresh else None) or floor_pins.line(tool, version)
        for tool in needed
        if (version := (tool_pins.installed_version(tool, env, repo) or (defaults.get(tool) if fresh else None)))
    ]
    if not lines:
        return []
    (repo / ".config").mkdir(exist_ok=True)
    (repo / ".config" / mise_tool.CONFIG).write_text("[tools]\n" + "\n".join(lines) + "\n", encoding="utf-8")
    changed = [".config/mise.toml"]
    if commands and shutil.which("mise", path=env.get("PATH")) is not None:
        failed = _launch(["mise", "lock"], repo, env)
        changed.append(".config/mise.lock" if failed is None else f"mise.lock FAILED: {failed}")
        if fresh and failed is None:
            gate_dependencies.install_tools(repo, env)
    return changed


def _linked_worktree(repo: Path, env: Mapping[str, str]) -> bool:
    own = init_hooks.git_query(repo, env, ["git", "rev-parse", "--path-format=absolute", "--git-dir"]).stdout.strip()
    shared = init_hooks.git_query(repo, env, ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]).stdout.strip()
    return bool(own) and bool(shared) and own != shared


def _write_beads(repo: Path, env: Mapping[str, str]) -> list[str]:
    if shutil.which("bd", path=env.get("PATH")) is None:
        return ["beads FAILED: bd is not installed"]
    try:
        linked = _linked_worktree(repo, env)
    except ValueError as exc:
        return [f"beads FAILED: {exc}"]
    if linked:
        return ["beads FAILED: this is a linked worktree and bd would write into the main checkout: run `beads = true` in [settings] there"]
    failed = _launch(["bd", "init", "--skip-hooks"], repo, env)
    return [".beads/ (bd init --skip-hooks)" if failed is None else f"beads FAILED: {failed}"]


_ENGINE_STRICT = re.compile(r"^\s*engine-strict\s*=\s*(\S*)", re.MULTILINE)


def npmrc_missing(repo: Path) -> list[str]:
    found: list[str] = []
    for folder in node_gate.vite_folders(repo):
        path = repo / folder / ".npmrc"
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        values = _ENGINE_STRICT.findall(text)
        if not values or values[-1] != "true":
            found.append(path.relative_to(repo).as_posix())
    return found


def write_npmrc(repo: Path) -> list[str]:
    written: list[str] = []
    for rel in npmrc_missing(repo):
        path = repo / rel
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        kept = [line for line in text.splitlines() if not _ENGINE_STRICT.match(line)]
        path.write_text("".join(f"{line}\n" for line in kept) + "engine-strict=true\n", encoding="utf-8")
        written.append(rel)
    return written


def _floor_steps(repo: Path, env: Mapping[str, str]) -> list[str]:
    today = local_today()
    extends = [_EXTENDS] if adopt.pending(repo, today) else []
    if not floor_adoption.due(repo, today):
        return [*extends, *([floor_adoption.MODULES_LABEL] if floor_adoption.modules_due(repo, today) else [])]
    return [*extends, floor_adoption.LABEL, *marker_contracts.marker_breaks(repo, today, env)]


@walk_cache()
def plan_steps(
    repo: Path, stacks: tuple[str, ...], env: Mapping[str, str], *, hooks: bool, beads: bool, drift: Sequence[str] | None = None
) -> list[str]:
    drift = pinned_render.drift(repo, env) if drift is None else drift
    profile = detect(repo, load_state(repo))
    steps: list[str] = []
    steps += pin_project.plan(repo, stacks)
    if any(name != config.STATE_FILE for name in config.state_files(repo)):
        steps.append("the blueprint state file in .config/blueprint.toml")
    if drift:
        steps.append("the justfile parts (.config/blueprint/*.just)")
    if _PYTHON & set(stacks) and _preset_text(repo)[1]:
        steps.append("the linter preset tables absent from pyproject.toml")
    steps += gate_dependencies.steps(repo)
    if _initial_setup(repo, profile) and not (repo / ".beads").exists():
        steps.append(
            "initialize the local task tracker; bd init creates a tracker setup commit; no remote is created; task auto-push stays enabled"
        )
    steps += _floor_steps(repo, env)
    steps += node_design.plan(repo)
    if _recipes_missing(repo, _kinds(profile)):
        steps.append("the stack's recipe files (tools/, policy/)")
    if npmrc_missing(repo):
        steps.append("the .npmrc of a Vite folder (engine-strict=true)")
    if hooks and _hook_config_missing(repo):
        steps.append(f"the hook config, then the git hooks ({hook_config.SHARED_HOOKS})")
    if beads and not (repo / ".beads").is_dir():
        steps.append("beads (bd init --skip-hooks)")
    if not any((repo / p).is_file() for p in (".config/mise.toml", mise_tool.CONFIG)) and _mise_needed(repo, profile, env):
        steps.append("mise.toml pins, from the versions of the tools on PATH")
    return steps


def _apply(
    repo: Path,
    steps: list[str],
    env: Mapping[str, str],
    planned_preset: tuple[str, list[str]],
    *,
    moved: list[str],
    hooks: bool,
    taken: frozenset[str],
    commands: bool,
) -> list[str]:
    first_setup = gate_dependencies.fresh(repo)
    starter = gate_dependencies.starter_files(repo)
    written = [*moved]
    if floor_adoption.MODULES_LABEL in steps:
        written += floor_adoption.declare_modules(repo, local_today())
    text, names = planned_preset
    if names:
        (repo / "pyproject.toml").write_text(text, encoding="utf-8")
        written.append(f"pyproject.toml ({', '.join(names)})")
    if any(s.startswith(mise_tool.CONFIG) for s in steps):
        written += _write_mise(repo, detect(repo, load_state(repo)), env, commands=commands, hooks=hooks)
    written += pin_project.write(repo, steps, shelf_sources.canonical_url(), shelf_sources.snapshot_tag())
    env = gate_dependencies.environment(repo, env, first_setup=first_setup) if commands else env
    written += gate_dependencies.write_files(repo, env, gate_dependencies.planned(repo) | starter, commands=commands)
    env = gate_dependencies.environment(repo, env, first_setup=first_setup) if commands else env
    if written or any(s.startswith("the justfile") for s in steps):
        written += render.write(repo, taken)
    if _EXTENDS in steps:
        written += adopt.write(repo, local_today())
    if any(s.startswith("the stack's recipe") for s in steps):
        written += _write_recipes(repo, _kinds(detect(repo, load_state(repo))))
    if any(s.startswith("the .npmrc") for s in steps):
        written += write_npmrc(repo)
    if hooks and any(s.startswith("the hook") for s in steps):
        written += _write_hooks(repo, env, starter, commands=commands)
    if commands and any(s.startswith("beads") for s in steps):
        written += _write_beads(repo, env)
    written += initial_beads.write(repo, env, steps) if commands else []
    return written


def _preflight(repo: Path, steps: list[str], env: Mapping[str, str], planned_preset: tuple[str, list[str]]) -> None:
    config.validate_state_move(repo)
    render.preflight(repo, pyproject_text=planned_preset[0] if planned_preset[1] else None)
    targets = pin_project.targets(repo, steps)
    if legacy := [name for name in config.state_files(repo) if name != config.STATE_FILE]:
        targets.append(config.STATE_FILE)
        agents_docs.require_removable(repo, legacy[0])
        if config.state(repo)[0].protected:
            targets.append(agents_block.FILE)
    if planned_preset[1]:
        targets.append("pyproject.toml")
    if floor_adoption.MODULES_LABEL in steps:
        targets.append(config.STATE_FILE)
    if _EXTENDS in steps:
        targets += [path for _, path in adopt.pending(repo, local_today()) if (repo / path).is_file()]
    if any(s.startswith("the stack's recipe") for s in steps):
        targets += [dst for _, dst in _recipes_missing(repo, _kinds(detect(repo, load_state(repo))))]
    if any(s.startswith("the .npmrc") for s in steps):
        targets += npmrc_missing(repo)
    if any(s.startswith("the hook") for s in steps):
        targets.append(hook_config.MOVED)
    targets += init_hooks.preflight_installations(repo, steps, env)
    if any(s.startswith(mise_tool.CONFIG) for s in steps):
        targets += _mise_targets(repo, steps, env)
    targets += list(gate_dependencies.planned(repo))
    for target in targets:
        agents_docs.require_writable(repo, target)


def _mise_targets(repo: Path, steps: list[str], env: Mapping[str, str]) -> list[str]:
    tools = set(_mise_needed(repo, detect(repo, load_state(repo)), env))
    groups = toml_table(_tables(repo)[0], "dependency-groups")
    rust_just = any(isinstance(deps, list) and any(str(d).startswith("rust-just") for d in deps) for deps in groups.values())
    if not rust_just:
        tools.add("just")
    tools.update(tool for tool, prefix in (("prek", "the hook"), ("bd", "beads")) if any(s.startswith(prefix) for s in steps))
    if not any(tool_pins.installed_version(tool, env, repo) for tool in sorted(tools)):
        return []
    return [".config/mise.toml", *([".config/mise.lock"] if shutil.which("mise", path=env.get("PATH")) is not None else [])]


def _validate(repo: Path) -> State | int:
    try:
        config.validate_state_move(repo)
        state = load_state(repo)
        _read_pyproject(repo)
        render.preflight(repo)
    except (ValueError, ModuleNotFoundError) as exc:
        sys.stderr.write(f"init: {exc}\n")
        return 2
    return state


def _move_and_apply(
    repo: Path, steps: list[str], env: Mapping[str, str], profile: Profile, *, hooks: bool, taken: frozenset[str], commands: bool
) -> tuple[list[str], bool, str] | int:
    moved: list[str] = []
    try:
        planned_preset = _planned_preset(repo) if _PYTHON & set(profile.stacks) else ("", [])
        _preflight(repo, steps, env, planned_preset)
        source = next(iter(config.state_files(repo)), config.STATE_FILE)
        try:
            moved = config.move_state(repo)
        except OSError as exc:
            msg = f"cannot move blueprint state to {config.STATE_FILE}: {exc.strerror or exc}"
            raise ValueError(msg) from exc
        written = _apply(repo, steps, env, planned_preset, moved=moved, hooks=hooks, taken=taken, commands=commands)
    except ValueError as exc:
        _report_refusal(exc, moved)
        return 2
    except ModuleNotFoundError as exc:
        if not str(exc).startswith("agent-doc templates unavailable:") and not (
            exc.path and str(exc).startswith(("cannot read ", "cannot write ", "cannot remove "))
        ):
            raise
        _report_refusal(exc, moved)
        return 2
    return written, bool(moved), source


def _report_refusal(exc: Exception, moved: list[str]) -> None:
    sys.stderr.write(f"init: {exc}\n")
    if moved:
        sys.stderr.write(f"init: already moved before the refusal: {', '.join(moved)}\n")


def _report_move(*, moved: bool, source: str, repo: Path, written: list[str]) -> None:
    if moved and config.state(repo)[0].protected:
        patterns = values.protected_paths(repo)
        files = [name.partition(" (")[0] for name in written]
        rewritten = [name for name in files if any(fnmatchcase(name, pattern) for pattern in patterns)]
        _out("protected: the owner must approve the changed protected paths when running the gate:")
        _out(f"{APPROVED_ENV}={','.join(dict.fromkeys([source, config.STATE_FILE, *rewritten]))}")


def write_plan(repo: Path, env: Mapping[str, str], taken: frozenset[str], chosen: SettingsConfig | None) -> list[str] | int:
    return _write_planned_files(repo, env, taken, chosen, commands=True)


def render_plan(repo: Path, env: Mapping[str, str], taken: frozenset[str]) -> list[str] | int:
    return _write_planned_files(repo, env, taken, None, commands=False)


def _write_planned_files(
    repo: Path, env: Mapping[str, str], taken: frozenset[str], chosen: SettingsConfig | None, *, commands: bool
) -> list[str] | int:
    state = _validate(repo)
    if isinstance(state, int):
        return state
    profile = detect(repo, state)
    if not profile.stacks:
        sys.stderr.write(f"apply: no stack detected in {repo} (no manifest found); declare one in .config/blueprint.toml\n")
        return 2
    if unprofiled := [s for s in profile.stacks if not _profiled(s)]:
        sys.stderr.write("".join(f"apply: {s} has no profile: blueprint cannot set it up or judge it\n" for s in unprofiled))
        return 2
    setup = chosen or state.settings
    steps = plan_steps(repo, profile.stacks, env, hooks=not setup.no_hooks, beads=setup.beads)
    applied = _move_and_apply(repo, steps, env, profile, hooks=not setup.no_hooks, taken=taken, commands=commands)
    if isinstance(applied, int):
        return applied
    written, moved, source = applied
    _report_move(moved=moved, source=source, repo=repo, written=written)
    return written


def setup_notes(repo: Path, env: Mapping[str, str], *, hooks: bool, beads: bool) -> list[str]:
    notes: list[str] = []
    folder = python_stack_folder(repo)
    manifest = "pyproject.toml" if folder == "." else f"{folder}/pyproject.toml"
    if not (repo / manifest).is_file():
        run = "uv run python -m gate_runner" if folder == "." else f"uv run --project {folder} python -m gate_runner"
        notes.append(
            f"needs: the rendered gate runs `{run}` (ADR 0023) and this repo has no {manifest}, so "
            f"`just check` fails with `No module named gate_runner` until a {manifest} pins blueprint and gate-runner at "
            f"{shelf_sources.snapshot_tag()}"
        )
    if not hooks:
        notes.append("hooks: off (`no-hooks = true` in [settings]); no git hook is installed")
    elif shutil.which("prek", path=env.get("PATH")) is None and not _hook_config_missing(repo):
        install = hook_config.install_command(repo)
        notes.append(f"hooks: prek is not installed, so no git hook was installed; run `mise install --locked`, then `{install}`")
    if not (beads or (repo / ".beads").is_dir()):
        notes.append("beads: not set up (`beads = true` in [settings] makes apply run `bd init --skip-hooks`; needs bd installed)")
    return notes
