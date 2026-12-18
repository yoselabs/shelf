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

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import agents_block, agents_docs, config, facts, hook_config, node_gate, preset, render, shelf_sources
from blueprint.concerns.mise import tool_pins
from blueprint.concerns.stacks.profile_data import load_profiles, profile_for
from blueprint.model import Context, toml_table, without_git_location
from blueprint.names import canonical_name
from blueprint.profile import detect, load_state
from blueprint.protected import APPROVED_ENV
from blueprint.runner import run as audit_run
from blueprint.tools import mise as mise_tool
from blueprint.tools import ruff as ruff_tool
from blueprint.tools.pyrefly import FILE as PYREFLY_FILE

if TYPE_CHECKING:
    from collections.abc import Mapping

    from blueprint.model import Profile
    from blueprint.profile import State

RECIPES = Path(__file__).resolve().parent / "recipes"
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
        return tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8")), True
    except (OSError, tomllib.TOMLDecodeError):
        return {}, False


def _preset_text(repo: Path) -> tuple[str, list[str]]:
    """The `[tool.*]` tables of the packaged preset the repo lacks, as text to append, and the names of the ones it adds."""
    data, ok = _tables(repo)
    if not ok:
        return "", []
    reference = tomllib.loads(preset.REFERENCE.read_text(encoding="utf-8"))
    tool = data.get("tool", {})
    tool = tool if isinstance(tool, dict) else dict[str, object]()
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
        (repo / hook_config.MOVED).write_text((RECIPES / "pre-commit-config.yaml").read_text(encoding="utf-8"), encoding="utf-8")
        changed.append(hook_config.MOVED)
    if shutil.which("prek", path=env.get("PATH")) is not None and changed:
        changed.append(_hook_install_result(repo, env))
    return changed


def _hook_install_result(repo: Path, env: Mapping[str, str]) -> str:
    try:
        location = _hooks_directory(repo, env)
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


_SAID = re.compile(r"\d+\.\d+\.\d+")
# tool -> the line mise.toml holds for it ({version} filled in); bd ships under another name.
_MISE_LINE = {"bd": '"github:gastownhall/beads" = {{ version = "{version}", bin = "bd" }}'}


def _installed_version(tool: str, env: Mapping[str, str]) -> str | None:
    """The x.y.z a tool on PATH says it is, the way the audit asks (`uv --version`, `bd --version`)."""
    argv = tool_pins.VERSION_ARGV.get(tool)
    if argv is None or shutil.which(argv[0], path=env.get("PATH")) is None:
        return None
    done = subprocess.run(argv, env=dict(env), capture_output=True, text=True, check=False, timeout=30)
    found = _SAID.search(done.stdout) if done.returncode == 0 else None
    return found.group() if found else None


def _mise_needed(repo: Path, profile: Profile, env: Mapping[str, str]) -> dict[str, str]:
    return tool_pins.needed(Context(repo=repo, profile=profile, env=dict(env)))


def _write_mise(repo: Path, profile: Profile, env: Mapping[str, str]) -> list[str]:
    """mise.toml pinning each tool the repo runs at the version found on PATH, then `mise lock`; a tool with no readable version is left."""
    lines = [
        _MISE_LINE.get(tool, '{tool} = "{version}"').format(tool=tool, version=version)
        for tool in _mise_needed(repo, profile, env)
        if (version := _installed_version(tool, env))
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
    own = _hooks_git_query(repo, env, ["git", "rev-parse", "--path-format=absolute", "--git-dir"]).stdout.strip()
    shared = _hooks_git_query(repo, env, ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]).stdout.strip()
    return bool(own) and bool(shared) and own != shared


def _write_beads(repo: Path, env: Mapping[str, str]) -> list[str]:
    """`bd init --skip-hooks` (bd never installs hooks: prek runs its events); the strict settings stay audit rows."""
    if shutil.which("bd", path=env.get("PATH")) is None:
        return ["beads FAILED: bd is not installed"]
    if _linked_worktree(repo, env):
        # 2026-12-15: bd init from a linked worktree wrote .beads into the main checkout and auto-committed editor files there.
        return ["beads FAILED: this is a linked worktree and bd would write into the main checkout: run `blueprint init --beads` there"]
    failed = _launch(["bd", "init", "--skip-hooks"], repo, env)
    return [".beads/ (bd init --skip-hooks)" if failed is None else f"beads FAILED: {failed}"]


def _shelf_sources_drift(repo: Path) -> bool:
    """Check only the root manifest; full manifest discovery belongs to `blueprint plan`."""
    data, ok = _tables(repo)
    return ok and any(
        source.get("tag") != shelf_sources.snapshot_tag()
        or source.get("git") != shelf_sources.canonical_url()
        or canonical_name(name) in shelf_sources.renamed()
        for name, source in shelf_sources.sources(data).items()
        if canonical_name(name) not in shelf_sources.removed()
    )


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


def plan_steps(repo: Path, stacks: tuple[str, ...], env: Mapping[str, str], *, hooks: bool, beads: bool) -> list[str]:
    profile = detect(repo, load_state(repo))
    steps: list[str] = []
    if any(name != config.STATE_FILE for name in config.state_files(repo)):
        steps.append("the blueprint state file in .config/blueprint.toml")
    if render.drift(repo):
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
            _preflight_hooks(repo, env)
    if any(s.startswith("beads") for s in steps) and shutil.which("bd", path=env.get("PATH")) is not None:
        _preflight_directory(repo, repo / ".beads")
        targets += [".gitignore", ".gitattributes"]
    if any(s.startswith(mise_tool.CONFIG) for s in steps):
        targets += _mise_targets(repo, steps, env)
    for target in targets:
        agents_docs.require_writable(repo, target)


def _preflight_directory(repo: Path, directory: Path) -> None:
    agents_docs.require_writable_directory(repo, directory.relative_to(repo, walk_up=True).as_posix())


def _hooks_git_query(repo: Path, env: Mapping[str, str], argv: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(argv, cwd=repo, env=without_git_location(env), capture_output=True, text=True, check=False, timeout=30)
    except (OSError, UnicodeDecodeError, subprocess.TimeoutExpired) as exc:
        message = f"cannot resolve git hooks: {exc}"
        raise ValueError(message) from exc


def _hooks_directory(repo: Path, env: Mapping[str, str]) -> Path | str:
    if shutil.which("git", path=env.get("PATH")) is None:
        return "git not found: hooks not installed"
    inside = _hooks_git_query(repo, env, ["git", "rev-parse", "--is-inside-work-tree"])
    if inside.stdout.strip() != "true" and not (repo / ".git").exists() and not (repo / ".git").is_symlink():
        return "not a git repository: hooks not installed"
    configured = _hooks_git_query(repo, env, ["git", "config", "--show-origin", "--show-scope", "--get", "core.hooksPath"])
    scope, _, value = configured.stdout.rstrip("\n").partition("\t")
    origin, _, value = value.partition("\t")
    if configured.returncode == 0 and value:
        flag = " --global" if scope == "global" else ""
        message = (
            f"core.hooksPath is set to {value}: prek will not install hooks; "
            f"unset it (git config{flag} --unset core.hooksPath; origin {origin}) or run init with --no-hooks"
        )
        raise ValueError(message)
    if configured.returncode not in {0, 1}:
        message = f"cannot resolve git hooks: {configured.stderr.strip()}"
        raise ValueError(message)
    done = _hooks_git_query(repo, env, ["git", "rev-parse", "--git-common-dir"])
    if done.returncode != 0 or not done.stdout.strip():
        message = f"cannot resolve git hooks: {done.stderr.strip() or 'git returned no hooks directory'}"
        raise ValueError(message)
    return repo / done.stdout.strip() / "hooks"


def _preflight_hooks(repo: Path, env: Mapping[str, str]) -> None:
    folder = _hooks_directory(repo, env)
    if isinstance(folder, str):
        return
    _preflight_directory(repo, folder)
    recipe = (RECIPES / "pre-commit-config.yaml").read_text(encoding="utf-8")
    for name in hook_config.install_types(recipe):
        for target in (folder / name, folder / f"{name}.legacy"):
            relative = target.relative_to(repo, walk_up=True).as_posix()
            if target.name == name:
                _require_replaceable_hook(target, relative)
            if target.is_file() or target.is_symlink():
                agents_docs.require_removable(repo, relative)
            else:
                agents_docs.require_writable(repo, relative)


def _require_replaceable_hook(target: Path, relative: str) -> None:
    if not target.is_file() or os.access(target, os.W_OK):
        return
    try:
        content = target.read_bytes()
    except OSError as exc:
        message = f"cannot read hook {relative}: {exc}"
        raise ValueError(message) from exc
    markers = (b"File generated by prek", b"File generated by pre-commit", b"138fd403232d2ddd5efb44317e38c552")
    if any(marker in content for marker in markers):
        message = f"cannot write hook {relative}: existing prek/pre-commit hook is read-only; make it writable before init"
        raise ValueError(message)


def _mise_targets(repo: Path, steps: list[str], env: Mapping[str, str]) -> list[str]:
    # Include tools introduced by render/hooks/beads, but a machine with no readable version writes no mise file.
    tools = set(_mise_needed(repo, detect(repo, load_state(repo)), env))
    groups = toml_table(_tables(repo)[0], "dependency-groups")
    rust_just = any(isinstance(deps, list) and any(str(d).startswith("rust-just") for d in deps) for deps in groups.values())
    if not rust_just:
        tools.add("just")
    tools.update(tool for tool, prefix in (("prek", "the hook"), ("bd", "beads")) if any(s.startswith(prefix) for s in steps))
    if not any(_installed_version(tool, env) for tool in sorted(tools)):
        return []
    return [".config/mise.toml", *([".config/mise.lock"] if shutil.which("mise", path=env.get("PATH")) is not None else [])]


def _validate(repo: Path) -> State | int:
    try:
        config.validate_state_move(repo)
        state = load_state(repo)
        render.preflight(repo)
    except (ValueError, ModuleNotFoundError) as exc:
        sys.stderr.write(f"init: {exc}\n")
        return 2
    return state


def _move_and_apply(
    repo: Path, steps: list[str], env: Mapping[str, str], profile: Profile, *, hooks: bool, taken: frozenset[str]
) -> tuple[list[str], bool, str] | int:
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
        sys.stderr.write(f"init: {exc}\n")
        return 2
    except ModuleNotFoundError as exc:
        if not str(exc).startswith("agent-doc templates unavailable:") and not (
            exc.path and str(exc).startswith(("cannot read ", "cannot write ", "cannot remove "))
        ):
            raise
        sys.stderr.write(f"init: {exc}\n")
        return 2
    return written, bool(moved), source


def _report_move(*, moved: bool, source: str, repo: Path) -> None:
    if moved and config.state(repo)[0].protected:
        _out("protected: the owner must approve both state paths when running the gate:")
        _out(f"{APPROVED_ENV}={source},{config.STATE_FILE}")


def write_plan(repo: Path, env: Mapping[str, str], taken: frozenset[str]) -> list[str] | int:
    """What `blueprint apply` writes: the `plan_steps` plan (hooks on, beads off), `taken` docs overwritten. The files, or an exit code."""
    state = _validate(repo)
    if isinstance(state, int):
        return state
    profile = detect(repo, state)
    steps = plan_steps(repo, profile.stacks, env, hooks=True, beads=False)
    applied = _move_and_apply(repo, steps, env, profile, hooks=True, taken=taken)
    return applied if isinstance(applied, int) else applied[0]


def run(repo: Path, *, hooks: bool, beads: bool, env: Mapping[str, str]) -> int:
    """detect, audit, plan, apply, then list what is left; the exit code of `blueprint init`."""
    repo = repo.expanduser().resolve()
    state = _validate(repo)
    if isinstance(state, int):
        return state
    profile = detect(repo, state)
    if not profile.stacks:
        sys.stderr.write(f"init: no stack detected in {repo} (no manifest found); declare one in .config/blueprint.toml\n")
        return 2
    files = dict(profile.stack_files)
    for stack in profile.stacks:
        _out(f"detect: {stack} ({files.get(stack, 'declared')})")
    if unprofiled := [s for s in profile.stacks if not _profiled(s)]:
        sys.stderr.write("".join(f"init: {s} has no profile: blueprint cannot set it up or judge it\n" for s in unprofiled))
        return 2
    if not (repo / "pyproject.toml").is_file():
        _out(
            "needs: the rendered gate runs `uv run python -m gate_runner` (ADR 0023) and this repo has no pyproject.toml, so "
            f"`just check` fails with `No module named gate_runner` until a pyproject.toml pins blueprint and gate-runner at "
            f"{shelf_sources.snapshot_tag()}"
        )
    first = audit_run(repo, env=dict(env))
    _out(f"audit: {sum(r.verdict.is_bad for r in first.rows)} of {len(first.rows)} checkpoints not passing")
    steps = plan_steps(repo, profile.stacks, env, hooks=hooks, beads=beads)
    _out("plan: " + ("; ".join(steps) if steps else "nothing missing"))
    applied = _move_and_apply(repo, steps, env, profile, hooks=hooks, taken=frozenset())
    if isinstance(applied, int):
        return applied
    written, moved, source = applied
    _out("apply: " + (", ".join(written) if written else "nothing to write"))
    _report_move(moved=moved, source=source, repo=repo)
    has_beads = beads or (repo / ".beads").is_dir()
    # Beads is the owner's choice: until it is made, its rows are a suggestion, not something init failed to set up.
    left = [r for r in audit_run(repo, env=dict(env)).rows if r.verdict.is_bad and (has_beads or r.concern != "backlog")]
    prek_missing = hooks and shutil.which("prek", path=env.get("PATH")) is None and not _hook_config_missing(repo)
    install = hook_config.install_command(repo)
    notes = [f"hooks: prek is not installed, so no git hook was installed; run `mise install --locked`, then `{install}`"] * prek_missing
    notes += [] if hooks else ["hooks: not installed (--no-hooks); run `blueprint init` without --no-hooks to install them"]
    _out("left:" + ("" if left or notes else " nothing"))
    for note in notes:
        _out(f"  {note}")
    for row in left:
        _out(f"  {row.id}: {row.evidence} -> {row.remediation}")
    _out("suggested:")
    if _shelf_sources_drift(repo):
        _out(f"  root pyproject.toml shelf pins differ from {shelf_sources.snapshot_tag()}: run `blueprint plan` for all manifests")
    if not has_beads:
        _out("  beads tracks the work and is recommended: `blueprint init --beads` (runs `bd init --skip-hooks`; needs bd installed)")
    _out("  the shelf's packages (git+tag dependencies) are listed in its catalog/README.md: depend on one only when it wins")
    return 1 if left else 0
