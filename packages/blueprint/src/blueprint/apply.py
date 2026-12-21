"""The fix of a failing row, shown as a diff in the Plan of bare `blueprint` and applied by `apply --approve DIGEST` (ADR 0042).

A fix is a function of the repo: it returns the commands it would run, the edits it would make and the files it would delete or
create, or None when it has nothing to do. Without `yes` nothing is written and no command runs.
"""

from __future__ import annotations

import difflib
import json
import re
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import config, config_removed, hidden_files_fix, hook_config, readonly_allowlist, shelf_sources, workspace_init
from blueprint.concerns.agents import allowlist
from blueprint.concerns.dev import session as dev_session_row
from blueprint.concerns.gate import gate_check_managed
from blueprint.concerns.git_hooks import gate_hooks, hooks
from blueprint.concerns.stacks import shelf_renamed_imports
from blueprint.concerns.tools import banned
from blueprint.model import REGISTRY, Context
from blueprint.profile import detect, load_state
from blueprint.runner import run_audit
from blueprint.tools import biome as biome_tool

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from blueprint.runner import Row

    Runner = Callable[[list[str], Path], int]

_TIMEOUT = 600  # a package install finishes in seconds; a hang is a failure, never a wait
_C8_FLAGS = "c8 --check-coverage --lines 80"
_C8_ADD = ["pnpm", "add", "-D", "-E", "c8"]
_BIOME_CONFIG = '{\n  "linter": { "enabled": true, "rules": { "recommended": true } },\n  "formatter": { "enabled": true }\n}\n'
_RECIPE_LINE = re.compile(r"^\S+:\d+ ")
# The one slow check a fix does not need: it runs `just check` in a fresh clone, and `status.apply` verifies once after its last write.
_VERIFIED_AT_THE_END = frozenset({"gate.clean-clone"})


@dataclass(frozen=True)
class Result:
    """What `apply` did (`applied`) or would do (`diff`); `message` says why when it did nothing."""

    applied: bool
    diff: str = ""
    message: str = ""


@dataclass(frozen=True)
class Fix:
    """Commands to run first; then `edits` (path -> text rewrite, read from disk after them), `creates`, `deletes`, then `after`."""

    commands: list[list[str]] = field(default_factory=list)
    after: list[list[str]] = field(default_factory=list)
    edits: dict[str, Callable[[str], str]] = field(default_factory=dict)
    creates: dict[str, str] = field(default_factory=dict)
    deletes: list[str] = field(default_factory=list)


def _c8_for_a_test_script(ctx: Context) -> Fix | None:
    """A node project whose tests are a script with no coverage tool: c8 wraps the script and enforces a floor."""
    manifest = ctx.repo / "package.json"
    if not manifest.is_file():
        return None
    data = json.loads(manifest.read_text(encoding="utf-8"))
    script = (data.get("scripts") or {}).get("test", "")
    deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
    if not script or "vitest" in deps or "--check-coverage" in script:
        return None

    def wrap(text: str) -> str:
        loaded = json.loads(text)
        loaded.setdefault("scripts", {})["test"] = f"{_C8_FLAGS} {script}"
        return json.dumps(loaded, indent=allowlist.json_indent(text), ensure_ascii=False) + ("\n" if text.endswith("\n") else "")

    return Fix(commands=[] if "c8" in deps else [_C8_ADD], edits={"package.json": wrap})


def _pnpm_in(folder: str, *words: str) -> list[str]:
    return ["pnpm", *(["--dir", folder] if folder else []), *words]


def _replace_with_biome(ctx: Context) -> Fix | None:
    """Remove eslint and prettier (dependencies, config files) and install Biome with a config where the first manifest is."""
    family = next(f for f in banned.families() if f.id == "biome-only")
    removals: dict[str, list[str]] = {}
    files: list[str] = []
    for tool in family.tools:
        for manifest, name in banned.node_dep_hits(ctx, tool):
            removals.setdefault(manifest, []).append(name)
        files += banned.named_files(ctx, tool)
    if not removals and not files:
        return None
    folders = [str(PurePosixPath(m).parent).removeprefix(".") for m in sorted(removals)] or [""]
    commands = [_pnpm_in(str(PurePosixPath(m).parent).removeprefix("."), "remove", *sorted(names)) for m, names in sorted(removals.items())]
    commands.append(_pnpm_in(folders[0], *family.replace_with[1:]))
    config = str(PurePosixPath(folders[0]) / biome_tool.JSON).removeprefix("./")
    creates = {} if any((ctx.repo / c).is_file() for c in (config, config + "c")) else {config: _BIOME_CONFIG}
    return Fix(commands=commands, creates=creates, deletes=sorted(set(files)))


def _manifest_folder(manifest: str) -> str:
    return str(PurePosixPath(manifest).parent).removeprefix(".")


def _hooks_install(ctx: Context) -> list[str]:
    return shlex.split(hook_config.install_command(ctx.repo))


def _hook_config_to_write(ctx: Context) -> dict[str, str]:
    """The recipe, unless the repo already has a hook config (prek then reads it)."""
    where = hook_config.locate(ctx.repo)
    return {} if (ctx.repo / where).is_file() else {where: hook_config.recipe_text(ctx.repo)}


def _uv_removals(ctx: Context, family: banned.Family) -> list[list[str]]:
    """`uv remove` per python dependency of a foreign hook tool, at the place (group, extra) and in the folder that holds it."""
    hits = sorted({hit for tool in family.tools for hit in banned.python_dep_hits(ctx, tool)})
    return [
        ["uv", "remove", *(["--directory", folder] if folder else []), *flags, name]
        for manifest, flags, name in hits
        for folder in [_manifest_folder(manifest)]
    ]


def _replace_with_prek(ctx: Context) -> Fix | None:
    """One git hook tool (owner decision 2026-12-18): remove the foreign tool (node dependencies, config files), write the hook config
    when the repo has none, install prek's hooks."""
    family = next(f for f in banned.families() if f.id == "prek-only")
    removals: dict[str, list[str]] = {}
    files: list[str] = []
    for tool in family.tools:
        for manifest, name in banned.node_dep_hits(ctx, tool):
            removals.setdefault(manifest, []).append(name)
        files += banned.named_files(ctx, tool)
    commands = [_pnpm_in(_manifest_folder(m), "remove", *sorted(names)) for m, names in sorted(removals.items())]
    commands += _uv_removals(ctx, family)
    return Fix(commands=[*commands, _hooks_install(ctx)], creates=_hook_config_to_write(ctx), deletes=sorted(set(files)))


def _unset_hooks_path(ctx: Context) -> Fix | None:
    """core.hooksPath set: unset it at the scope that holds it (`git config --show-scope`), then install prek's hooks."""
    scope, value = gate_hooks.held_hooks_path(ctx)
    if not value:
        return None
    unset = ["git", "config", f"--{scope}", "--unset", "core.hooksPath"]
    return Fix(commands=[unset, _hooks_install(ctx)], creates=_hook_config_to_write(ctx))


_SETTINGS = ".claude/settings.json"


def _session_start_hook(ctx: Context) -> Fix | None:
    """The SessionStart hook that runs the workspace init (`agents.workspace-init-hook`): added to the settings the repo has, never
    replacing what is there; a settings file of another shape is left to its owner."""
    entry = {"hooks": [{"type": "command", "command": workspace_init.HOOK_COMMAND}]}
    target = ctx.repo / _SETTINGS
    if not target.is_file():
        fresh = json.dumps({"hooks": {"SessionStart": [entry]}}, indent=2) + "\n"
        stacks = ctx.profile.stacks  # a new file is born whole
        return Fix(creates={_SETTINGS: allowlist.merge(fresh, readonly_allowlist.render_allow(stacks, ctx.settings.allow))})
    loaded = json.loads(target.read_text(encoding="utf-8"))  # invalid JSON raises: the owner fixes the file, a guess would hide it
    if (
        not isinstance(loaded, dict)
        or not isinstance(loaded.get("hooks", {}), dict)
        or not isinstance(loaded.get("hooks", {}).get("SessionStart", []), list)
    ):
        return None

    def add(text: str) -> str:
        data = json.loads(text)
        data.setdefault("hooks", {}).setdefault("SessionStart", []).append(entry)
        return json.dumps(data, indent=allowlist.json_indent(text), ensure_ascii=False) + ("\n" if text.endswith("\n") else "")

    return Fix(edits={_SETTINGS: add})


def _render_allowlist(ctx: Context) -> Fix | None:
    """The rendered read-only allowlist appended to `permissions.allow`; the file is created when only `[settings] allow` asks for it."""
    lacking = allowlist.missing(ctx)
    if not lacking:
        return None
    if not (ctx.repo / _SETTINGS).is_file():
        return Fix(creates={_SETTINGS: allowlist.merge("{}\n", lacking)})
    return Fix(edits={_SETTINGS: lambda text: allowlist.merge(text, lacking)})


def _move_renamed_imports(ctx: Context) -> Fix | None:
    """Each import of a module a renamed shelf package moved names the new module: the module name changes, nothing else of the file."""
    found = shelf_renamed_imports.edits(ctx)
    return Fix(edits=found) if found else None


def _restore_hook_entries(ctx: Context) -> Fix | None:
    """A recipe-owned hook (`blueprint-hook`, `gate`) whose entry drifted: its `entry:` line becomes the recipe's, the rest stays."""
    where = hook_config.locate(ctx.repo)
    shipped = hooks.recipe_owned_entries(ctx.repo)
    if not (ctx.repo / where).is_file():
        return None
    return Fix(edits={where: lambda text: hooks.restore_entries(text, shipped)})


def _managed_check(ctx: Context) -> Fix | None:
    """A hand-written `check`: the rendered parts are written and imported, the recipe is dropped (what it ran stays the owner's)."""
    swap = gate_check_managed.replacement(ctx)
    return None if swap is None else Fix(edits=swap[0], creates=swap[1])


def _widen_lint_coverage(ctx: Context) -> Fix | None:
    """Hidden files: Biome reads the code folders it missed, a ruff exclude the defaults already serve goes (D2b)."""
    found = hidden_files_fix.edits(ctx.repo)
    return Fix(edits=found) if found else None


def _drop_removed_config_keys(ctx: Context) -> Fix | None:
    """The config keys the schema dropped are deleted from blueprint.toml (shelf-nbmm.206)."""
    name = next(iter(config.state_files(ctx.repo)), None)
    found = config_removed.edits(ctx.toml(name) if name else {}, name)
    return Fix(edits=found) if found else None


def _pin_as_tag(name: str, tag: str) -> Callable[[str], str]:
    """`uv add name @ git+url@tag` records the tag as `rev`; the shelf spelling is `tag` (a no-op when the entry is not there yet)."""
    line = re.compile(rf'^({re.escape(name)} = \{{.*?)\brev = "{re.escape(tag)}"', re.MULTILINE)
    return lambda text: line.sub(rf'\1tag = "{tag}"', text)


def _add_any_dev(ctx: Context) -> Fix | None:
    """The `any-dev` dev dependency from the shelf snapshot tag, as a PEP 508 direct reference (every uv takes it, `--git` is newer).

    `uv add` writes `rev = "<tag>"`, so the entry is rewritten to the shelf's `tag =` spelling and the lock refreshed after it.
    """
    pyproject, folder = ctx.py("pyproject.toml"), ctx.py_folder()
    if not (ctx.repo / pyproject).is_file() or dev_session_row.has_dependency(ctx, pyproject):
        return None
    package, tag = dev_session_row.PACKAGE, shelf_sources.snapshot_tag()
    where = [] if folder == "." else ["--directory", folder]
    reference = f"{package} @ git+{shelf_sources.canonical_url()}@{tag}#subdirectory=packages/{package}"
    return Fix(
        commands=[["uv", "add", *where, "--group", "dev", reference]],
        edits={pyproject: _pin_as_tag(package, tag)},
        after=[["uv", "lock", *where]],
    )


_FIXES: dict[str, Callable[[Context], Fix | None]] = {
    "dev.session-declared": _add_any_dev,
    "stack.hidden-files": _widen_lint_coverage,
    "stack.removed-config-keys": _drop_removed_config_keys,
    "tools.prek-only": _replace_with_prek,
    "gate.hooks-installed": _unset_hooks_path,
    "stack.node.coverage": _c8_for_a_test_script,
    "tools.biome-only": _replace_with_biome,
    "agents.workspace-init-hook": _session_start_hook,
    "agents.read-only-allowlist": _render_allowlist,
    "gate.check-managed": _managed_check,
    "hooks.entry-is-the-recipe": _restore_hook_entries,
    shelf_renamed_imports.AUTO_ROW: _move_renamed_imports,
}


def _diff(root: Path, fix: Fix) -> str:
    lines = [f"run: {' '.join(c)}" for c in fix.commands]
    for rel, edit in fix.edits.items():
        old = (root / rel).read_text(encoding="utf-8")
        lines.extend(difflib.unified_diff(old.splitlines(), edit(old).splitlines(), f"a/{rel}", f"b/{rel}", lineterm=""))
    lines += [f"delete: {rel}" for rel in fix.deletes]
    lines += [f"create: {rel}" for rel in fix.creates]
    lines += [f"then run: {' '.join(c)}" for c in fix.after]
    return "\n".join(lines)


def _run_command(argv: list[str], cwd: Path) -> int:
    return subprocess.run(argv, cwd=cwd, check=False, timeout=_TIMEOUT).returncode


def _context(root: Path, env: Mapping[str, str]) -> Context:
    state = load_state(root)
    return Context(repo=root, profile=detect(root, state), settings=state.settings, env=dict(env))


def _left_over(root: Path, env: Mapping[str, str]) -> str:
    """Recipe lines that still run a foreign tool: the engine names them, an owner or agent edits them."""
    family = next(f for f in banned.families() if f.id == "biome-only")
    lines = [item for items in banned.evidence(_context(root, env), family).values() for item in items if _RECIPE_LINE.match(item)]
    return "; still to edit by hand: " + ", ".join(lines) if lines else ""


def _write_files(root: Path, fix: Fix) -> None:
    """The fix's edits, creates and deletes."""
    for rel, edit in fix.edits.items():  # the commands may have changed the file: edit what is on disk now
        target = root / rel
        target.write_text(edit(target.read_text(encoding="utf-8")), encoding="utf-8")
    for rel, text in fix.creates.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    for rel in fix.deletes:
        (root / rel).unlink(missing_ok=True)


def _first_failure(commands: list[list[str]], runner: Runner, root: Path) -> str:
    """The first command that exits non-zero, as a line; empty when all pass."""
    return next((" ".join(argv) for argv in commands if runner(argv, root) != 0), "")


def _execute_fix(root: Path, fix: Fix, runner: Runner) -> str:
    """Run the fix: commands, file changes, `after`. The failure message of the first command that fails, empty when all went through."""
    failed = _first_failure(fix.commands, runner, root)
    if failed:
        return f"`{failed}` failed; nothing else was written"
    _write_files(root, fix)
    failed = _first_failure(fix.after, runner, root)
    return f"`{failed}` failed after the files were written" if failed else ""


def apply(root: Path, row_id: str, *, yes: bool, env: Mapping[str, str], runner: Runner = _run_command) -> Result:
    """Show the fix for `row_id`, and with `yes` make it. Nothing to fix, or no fix known: a Result that says so."""
    if row_id not in _FIXES:
        return Result(applied=False, message=f"{row_id}: no fix Blueprint can apply; the row's install text says what to do")
    concern = next((chk.concern for chk in REGISTRY if chk.id == row_id), None)  # None: a row of a multi-row check, the whole audit
    row = next((r for r in run_audit(root, concern=concern, env=dict(env), skip=_VERIFIED_AT_THE_END).rows if r.id == row_id), None)
    if row is None or not row.verdict.is_bad:
        return Result(applied=False, message=f"{row_id}: nothing to apply, the row is not failing")
    fix = _FIXES[row_id](_context(root, env))
    if fix is None:
        return Result(applied=False, message=f"{row_id}: nothing to apply here")
    diff = _diff(root, fix)
    if not yes:
        return Result(applied=False, diff=diff, message="dry run: nothing written; rerun with --yes to apply")
    failure = _execute_fix(root, fix, runner)
    if failure:
        return Result(applied=False, diff=diff, message=failure)
    return Result(applied=True, diff=diff, message="applied" + _left_over(root, env))


def write_files(root: Path, env: Mapping[str, str], rows: Sequence[Row]) -> frozenset[str]:
    """The file edits, creates and deletes of every failing row's fix, never its commands; the paths written. A throwaway copy of
    the repo takes them, so a plan can judge what `apply` would leave."""
    done: set[str] = set()
    for row in rows:
        fix = _FIXES[row.id](_context(root, env)) if row.id in _FIXES and row.verdict.is_bad else None
        if fix is None:
            continue
        for rel, edit in fix.edits.items():
            (root / rel).write_text(edit((root / rel).read_text(encoding="utf-8")), encoding="utf-8")
        for rel, text in fix.creates.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        for rel in fix.deletes:
            (root / rel).unlink(missing_ok=True)
        done |= {*fix.edits, *fix.creates, *fix.deletes}
    return frozenset(done)


def fixes(root: Path, env: Mapping[str, str], rows: Sequence[Row]) -> dict[str, str]:
    """Row id -> the diff of its fix, for each failing row that has one: what `blueprint` lists in its Plan."""
    found: dict[str, str] = {}
    for row in rows:
        fix = _FIXES[row.id](_context(root, env)) if row.id in _FIXES and row.verdict.is_bad else None
        if fix is not None:
            found[row.id] = _diff(root, fix)
    return found
