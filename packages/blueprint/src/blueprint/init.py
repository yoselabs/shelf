"""`blueprint init`: set a repo up from an installed blueprint, no shelf clone.

Four phases, in this order, each printed under its own name:

1. detect: scan the files for the stacks present, and say which files said so. A detected stack with no profile is an error, and so is a
   repo with no stack: the audit cannot judge what it cannot name, and the plan would be a guess.
2. audit: run every checkpoint, so the plan starts from what the repo already has.
3. plan: the steps that are missing, and only those.
4. apply: write them. A file the repo already has is never overwritten: `ruff.toml`, `pyrefly.toml`, a `[tool.ruff]` table, the
   hook config, the justfile's own recipes stay as written.

It ends with `left:`, the checkpoints that still do not pass, each with its remediation: what init could not set up. Exit 0 when none
is left, 1 when some are, 2 when it could not start. A second run on a finished repo writes nothing.
"""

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
    facts,
    hook_config,
    init_hooks,
    node_gate,
    pinned_render,
    preset,
    pyproject_shape,
    render,
    shelf_sources,
    values,
    versions,
)
from blueprint.concerns.mise import tool_pins
from blueprint.concerns.stacks.profile_data import load_profiles, profile_for
from blueprint.model import Context, toml_table, without_git_location
from blueprint.profile import detect, load_state
from blueprint.protected import APPROVED_ENV
from blueprint.stack_manifests import python_stack_folder
from blueprint.tools import biome as biome_tool
from blueprint.tools import mise as mise_tool
from blueprint.tools import ruff as ruff_tool
from blueprint.tools.pyrefly import FILE as PYREFLY_FILE

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.config import SettingsConfig
    from blueprint.model import Profile
    from blueprint.profile import State

RECIPES = init_hooks.RECIPES
# What a stack or framework needs beside the justfile: the recipe file, and where the repo keeps its own copy of it. A copy the repo
# has is never rewritten: "the repo copies it and owns the copy".
RECIPE_TARGETS = {
    "dockerfile": (("check_dockerfile_pins.py", "tools/check_dockerfile_pins.py"),),
    "compose": (("compose_policy.rego", "policy/compose.rego"),),
    "dotnet": (("check_coverage.py", "tools/check_coverage.py"),),
    "godot": (("check_godot.py", "tools/check_godot.py"), ("godot-test.just", "tools/godot-test.just")),
    "unity": (("unity_integrity.py", "tools/unity_integrity.py"),),
}
_PYTHON = {"python-uv", "python"}
_TOOL_TIMEOUT = 300  # prek install, mise lock, bd init: each finishes in seconds; a hang is a reported failure, never a wait


def _profiled(stack: str) -> bool:
    return profile_for(stack, load_profiles()) is not None


def _out(text: str) -> None:
    sys.stdout.write(text + "\n")


def _tables(repo: Path) -> tuple[dict[str, object], bool]:
    """pyproject.toml parsed, and whether it parsed at all."""
    try:
        return pyproject_shape.read(repo / "pyproject.toml"), True
    except (OSError, tomllib.TOMLDecodeError):
        return {}, False


def _read_pyproject(repo: Path) -> None:
    """Refuse a pyproject of the wrong shape up front, before any reader below indexes it (`TomlShapeError` is a ValueError)."""
    _tables(repo)


def _preset_text(repo: Path) -> tuple[str, list[str]]:
    """The `[tool.*]` tables of the packaged preset the repo lacks, as text to append, and the names of the ones it adds."""
    data, ok = _tables(repo)
    if not ok:
        return "", []
    reference = tomllib.loads(preset.REFERENCE.read_text(encoding="utf-8"))
    tool = toml_table(data, "tool")
    chunks: dict[str, str] = {}
    if "ruff" not in tool and not any((repo / n).is_file() for n in ruff_tool.FILES[:2]):
        select, ignore = preset.toml_value(reference["ruff-select"]), preset.toml_value(reference["ruff-ignore"])
        chunks["tool.ruff.lint"] = f"[tool.ruff.lint]\nselect = {select}\nignore = {ignore}\n"
    if "pyrefly" not in tool and not (repo / PYREFLY_FILE).is_file():
        kinds = "".join(f'{k} = "error"\n' for k in reference["pyrefly-errors"])
        chunks["tool.pyrefly.errors"] = f"[tool.pyrefly.errors]\n{kinds}"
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
    except tomllib.TOMLDecodeError:  # the owner's file wins, without a write-and-undo
        return "", []
    return planned, names


def _launch(argv: list[str], repo: Path, env: Mapping[str, str]) -> str | None:
    """Run a setup tool in the repo; None when it succeeded, else why it did not."""
    try:
        done = subprocess.run(argv, cwd=repo, env=dict(env), capture_output=True, text=True, check=False, timeout=_TOOL_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"timed out after {_TOOL_TIMEOUT}s"
    return None if done.returncode == 0 else done.stderr.strip()


def _hook_config_missing(repo: Path) -> bool:
    return not (repo / hook_config.MOVED).is_file() and not (repo / hook_config.ROOT).is_file()


def _write_hooks(repo: Path, env: Mapping[str, str]) -> list[str]:
    """The hook config when absent, then prek's own install; the latter only when prek is on PATH."""
    changed: list[str] = []
    if _hook_config_missing(repo):
        (repo / hook_config.MOVED).parent.mkdir(parents=True, exist_ok=True)
        (repo / hook_config.MOVED).write_text(hook_config.recipe_text(repo), encoding="utf-8")
        changed.append(hook_config.MOVED)
    if shutil.which("prek", path=env.get("PATH")) is not None and changed:
        changed.append(_hook_install_result(repo, env))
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
    """The stacks and frameworks whose recipe files a repo may need; the compose policy only for a deployed repo (the rows that read it)."""
    names = (*profile.stacks, *(name for name, _ in profile.frameworks))
    return names if facts.is_deployed(profile) else tuple(n for n in names if n != "compose")


# tool -> the line mise.toml holds for it ({version} filled in); bd ships under another name.
_MISE_LINE = {
    "bd": '"github:gastownhall/beads" = {{ version = "{version}", bin = "bd" }}',
    biome_tool.NAME: f'"github:biomejs/{biome_tool.NAME}" = {{{{ version = "{{version}}", bin = "{biome_tool.NAME}", '
    f'version_prefix = "@biomejs/{biome_tool.NAME}@" }}}}',
}


def _installed_version(tool: str, env: Mapping[str, str], repo: Path) -> str | None:
    """The release a tool on PATH says it is, the way the audit asks (`uv --version`, `bd --version`)."""
    argv = tool_pins.VERSION_ARGV.get(tool)
    if argv is None or shutil.which(argv[0], path=env.get("PATH")) is None:
        return None
    # In the repo, not in blueprint's own cwd: the release pinned there is the one that folder runs.
    asked = {**env, **mise_tool.NO_AUTO_INSTALL}
    done = subprocess.run(argv, cwd=repo, env=asked, capture_output=True, text=True, check=False, timeout=30)
    return versions.printed_release(done.stdout) if done.returncode == 0 else None


def _mise_needed(repo: Path, profile: Profile, env: Mapping[str, str]) -> dict[str, str]:
    return tool_pins.needed(Context(repo=repo, profile=profile, env=dict(env)))


def _write_mise(repo: Path, profile: Profile, env: Mapping[str, str]) -> list[str]:
    """mise.toml pinning each tool the repo runs at the version found on PATH, then `mise lock`; a tool with no readable version is left."""
    lines = [
        _MISE_LINE.get(tool, '{tool} = "{version}"').format(tool=tool, version=version)
        for tool in _mise_needed(repo, profile, env)
        if (version := _installed_version(tool, env, repo))
    ]
    if not lines:
        return []
    (repo / ".config").mkdir(exist_ok=True)
    (repo / ".config" / mise_tool.CONFIG).write_text("[tools]\n" + "\n".join(lines) + "\n", encoding="utf-8")
    changed = [".config/mise.toml"]
    if shutil.which("mise", path=env.get("PATH")) is not None:
        failed = _launch(["mise", "lock"], repo, env)
        changed.append(".config/mise.lock" if failed is None else f"mise.lock FAILED: {failed}")
    return changed


def _linked_worktree(repo: Path, env: Mapping[str, str]) -> bool:
    """True when `repo` is a linked worktree: its git dir is not the shared one."""
    own = init_hooks.git_query(repo, env, ["git", "rev-parse", "--path-format=absolute", "--git-dir"]).stdout.strip()
    shared = init_hooks.git_query(repo, env, ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]).stdout.strip()
    return bool(own) and bool(shared) and own != shared


def _write_beads(repo: Path, env: Mapping[str, str]) -> list[str]:
    """`bd init --skip-hooks` (bd never installs hooks: prek runs its events); the strict settings stay audit rows."""
    if shutil.which("bd", path=env.get("PATH")) is None:
        return ["beads FAILED: bd is not installed"]
    try:
        linked = _linked_worktree(repo, env)
    except ValueError as exc:
        return [f"beads FAILED: {exc}"]
    if linked:
        # 2026-12-15: bd init from a linked worktree wrote .beads into the main checkout and auto-committed editor files there.
        return ["beads FAILED: this is a linked worktree and bd would write into the main checkout: run `beads = true` in [settings] there"]
    failed = _launch(["bd", "init", "--skip-hooks"], repo, env)
    return [".beads/ (bd init --skip-hooks)" if failed is None else f"beads FAILED: {failed}"]


_ENGINE_STRICT = re.compile(r"^\s*engine-strict\s*=\s*(\S*)", re.MULTILINE)


def npmrc_missing(repo: Path) -> list[str]:
    """The `.npmrc` of each Vite folder that does not say `engine-strict=true` (the `framework.vite.project-hygiene` row reads the same)."""
    found: list[str] = []
    for folder in node_gate.vite_folders(repo):
        path = repo / folder / ".npmrc"
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        values = _ENGINE_STRICT.findall(text)
        if not values or values[-1] != "true":
            found.append(path.relative_to(repo).as_posix())
    return found


def write_npmrc(repo: Path) -> list[str]:
    """Make each Vite folder's `.npmrc` say `engine-strict=true`: create it, or append the line; never overwrite what else it holds."""
    written: list[str] = []
    for rel in npmrc_missing(repo):
        path = repo / rel
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        kept = [line for line in text.splitlines() if not _ENGINE_STRICT.match(line)]  # a stale `engine-strict=false` is replaced
        path.write_text("".join(f"{line}\n" for line in kept) + "engine-strict=true\n", encoding="utf-8")
        written.append(rel)
    return written


def plan_steps(
    repo: Path, stacks: tuple[str, ...], env: Mapping[str, str], *, hooks: bool, beads: bool, drift: Sequence[str] | None = None
) -> list[str]:
    """What `init` would write; `drift`: what differs from the render, when the caller has judged it (else the pinned engine does)."""
    profile = detect(repo, load_state(repo))
    steps: list[str] = []
    if any(name != config.STATE_FILE for name in config.state_files(repo)):
        steps.append("the blueprint state file in .config/blueprint.toml")
    if pinned_render.drift(repo, env) if drift is None else drift:  # judged by the engine that renders it (shelf-nbmm.164)
        steps.append("the justfile parts (.config/blueprint/*.just)")
    if _PYTHON & set(stacks) and _preset_text(repo)[1]:
        steps.append("the linter preset tables absent from pyproject.toml")
    if _recipes_missing(repo, _kinds(profile)):
        steps.append("the stack's recipe files (tools/, policy/)")
    if npmrc_missing(repo):
        steps.append("the .npmrc of a Vite folder (engine-strict=true)")
    if hooks and _hook_config_missing(repo):
        steps.append("the hook config, then the git hooks")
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
) -> list[str]:
    written = list(moved)
    text, names = planned_preset
    if names:
        (repo / "pyproject.toml").write_text(text, encoding="utf-8")
        written.append(f"pyproject.toml ({', '.join(names)})")
    if written or any(s.startswith("the justfile") for s in steps):
        written += render.write(repo, taken)
    if any(s.startswith("the stack's recipe") for s in steps):
        written += _write_recipes(repo, _kinds(detect(repo, load_state(repo))))
    if any(s.startswith("the .npmrc") for s in steps):
        written += write_npmrc(repo)
    if hooks and any(s.startswith("the hook") for s in steps):
        written += _write_hooks(repo, env)
    if any(s.startswith("beads") for s in steps):
        written += _write_beads(repo, env)
    if any(s.startswith(mise_tool.CONFIG) for s in steps):  # last: the pins follow what the steps above made the repo run
        written += _write_mise(repo, detect(repo, load_state(repo)), env)
    return written


def _preflight(repo: Path, steps: list[str], env: Mapping[str, str], planned_preset: tuple[str, list[str]]) -> None:
    config.validate_state_move(repo)
    render.preflight(repo, pyproject_text=planned_preset[0] if planned_preset[1] else None)
    targets: list[str] = []
    if legacy := [name for name in config.state_files(repo) if name != config.STATE_FILE]:
        targets.append(config.STATE_FILE)
        agents_docs.require_removable(repo, legacy[0])
        if config.state(repo)[0].protected:
            targets.append(agents_block.FILE)  # moving the state changes its own row even when the old table is current
    if planned_preset[1]:
        targets.append("pyproject.toml")
    if any(s.startswith("the stack's recipe") for s in steps):
        targets += [dst for _, dst in _recipes_missing(repo, _kinds(detect(repo, load_state(repo))))]
    if any(s.startswith("the .npmrc") for s in steps):
        targets += npmrc_missing(repo)
    if any(s.startswith("the hook") for s in steps):
        targets.append(hook_config.MOVED)
        if shutil.which("prek", path=env.get("PATH")) is not None:
            init_hooks.preflight_hooks(repo, env)
    if any(s.startswith("beads") for s in steps) and shutil.which("bd", path=env.get("PATH")) is not None:
        init_hooks.preflight_directory(repo, repo / ".beads")
        targets += [".gitignore", ".gitattributes"]
    if any(s.startswith(mise_tool.CONFIG) for s in steps):
        targets += _mise_targets(repo, steps, env)
    for target in targets:
        agents_docs.require_writable(repo, target)


def _mise_targets(repo: Path, steps: list[str], env: Mapping[str, str]) -> list[str]:
    # Include tools introduced by render/hooks/beads, but a machine with no readable version writes no mise file.
    tools = set(_mise_needed(repo, detect(repo, load_state(repo)), env))
    groups = toml_table(_tables(repo)[0], "dependency-groups")
    rust_just = any(isinstance(deps, list) and any(str(d).startswith("rust-just") for d in deps) for deps in groups.values())
    if not rust_just:
        tools.add("just")
    tools.update(tool for tool, prefix in (("prek", "the hook"), ("bd", "beads")) if any(s.startswith(prefix) for s in steps))
    if not any(_installed_version(tool, env, repo) for tool in sorted(tools)):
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
    repo: Path, steps: list[str], env: Mapping[str, str], profile: Profile, *, hooks: bool, taken: frozenset[str]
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
        written = _apply(repo, steps, env, planned_preset, moved=moved, hooks=hooks, taken=taken)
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
    if moved:  # the owner must learn the repo is half-migrated: the state file already left its old place
        sys.stderr.write(f"init: already moved before the refusal: {', '.join(moved)}\n")


def _report_move(*, moved: bool, source: str, repo: Path, written: list[str]) -> None:
    """The approval line: both state paths, and each file the render rewrote that a `[[protected]]` pattern covers."""
    if moved and config.state(repo)[0].protected:
        patterns = values.protected_paths(repo)
        files = [name.partition(" (")[0] for name in written]  # "AGENTS.md (values region)" names the file before the note
        rewritten = [name for name in files if any(fnmatchcase(name, pattern) for pattern in patterns)]
        _out("protected: the owner must approve the changed protected paths when running the gate:")
        _out(f"{APPROVED_ENV}={','.join(dict.fromkeys([source, config.STATE_FILE, *rewritten]))}")


def write_plan(repo: Path, env: Mapping[str, str], taken: frozenset[str], chosen: SettingsConfig | None) -> list[str] | int:
    """What `blueprint apply` writes (hooks and beads by the config, or `chosen`), `taken` docs overwritten: the files, or an exit code."""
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
    applied = _move_and_apply(repo, steps, env, profile, hooks=not setup.no_hooks, taken=taken)
    if isinstance(applied, int):
        return applied
    written, moved, source = applied
    _report_move(moved=moved, source=source, repo=repo, written=written)
    return written


def setup_notes(repo: Path, env: Mapping[str, str], *, hooks: bool, beads: bool) -> list[str]:
    """What the owner should know about the repo's setup beyond the files: a missing manifest, hooks, shelf pins, beads."""
    notes: list[str] = []
    folder = python_stack_folder(repo)  # the project the rendered gate names (`uv run --project <folder>`; ADR 0034)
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
