from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import gate_graph, module_paths, snippets
from blueprint.engine.ownership import Part
from blueprint.engine.ownership import roots as ownership_roots
from blueprint.model import Finding, FixedBy, failing
from blueprint.model_walk import walk_cache, walk_memo
from blueprint.parts_folder import FOLDER
from blueprint.profile import load_state, python_stack_folder
from blueprint.projects import has_sources
from blueprint.stacks.node import (
    build_claims,
    coverage_floors,
    discovery,
    node_openapi,
    node_output_evidence,
    settings_commands,
)
from blueprint.stacks.node.part_scope import configured_parts, part_at
from blueprint.stacks.node.settings import VITE_CONFIGS, needs_loader, resolve_settings
from blueprint.tools import codespell as codespell_tool
from blueprint.tools import typos as typos_tool

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.project_roots import Root
    from blueprint.stacks.node.settings import NodeSettings

LOCKFILE = "pnpm-lock.yaml"
INSTALL = "pnpm install --frozen-lockfile"
RUN = "pnpm exec"


def coverage_ratchets(repo: Path) -> dict[str, dict[str, int] | int]:
    return coverage_floors.values(repo)


def coverage_problem(repo: Path) -> str:
    return coverage_floors.problem(repo)


_HEADER = (
    "# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it\n"
    "# only through a declared override (gate.recipe-shadowing).\n"
    "# The node stack: each step runs the tool whose config the folder commits (Biome, tsc, knip, dependency-cruiser,\n"
    "# vitest), after one locked install.\n"
)
_MODULE_HEADER = (
    "# Rendered by `blueprint gate render` -- never edit. The body of the `{name}` module: `{folder}/mod.just` imports it and holds the\n"
    "# repo's own recipes for the folder (a recipe of the same name there replaces one here only through a declared override).\n"
    "# The node stack: each step runs the tool whose config the folder commits (Biome, tsc, knip, dependency-cruiser,\n"
    "# vitest), after one locked install. A module recipe runs in its folder.\n"
)
SLOTS = ("lint", "spell", "types", "deps", "arch", "test", "dep-audit")
RELEASE_ONLY = ("test-all",)
INPUT_STEPS = tuple(f"ui-{slot}" for slot in SLOTS)
NODE_PART = f"{FOLDER}/node.just"
_INSTALL_FUNCTION = Path(__file__).resolve().parent / "data" / "node-install"


@dataclass(frozen=True)
class NodePlan:
    folder: str
    steps: tuple[str, ...]
    files: dict[str, str]
    module: str = ""
    build: str = ""
    lock_folder: str = "."
    config_inputs: tuple[str, ...] = ()

    @property
    def whole(self) -> dict[str, str]:
        return {step: f"{step}-all" for step in self.steps if step.rsplit("::", 1)[-1] in {"test", "ui-test"}}

    @property
    def inputs_keys(self) -> dict[str, str]:
        return {f"ui-{step.rsplit('::', 1)[-1].removeprefix('ui-')}": step for step in self.steps}

    @property
    def shared_inputs(self) -> list[str]:
        if self.folder == self.lock_folder:
            return list(self.config_inputs)
        prefix = "" if self.lock_folder == "." else f"{self.lock_folder}/"
        shared = [prefix + name for name in ("**", LOCKFILE, "package.json", "pnpm-workspace.yaml", ".npmrc", "knip.*", "biome.json*")]
        return shared + list(self.config_inputs)


def _node_parts(repo: Path) -> tuple[Part, ...]:
    return configured_parts(repo)


def node_folders(repo: Path) -> list[str]:
    return [part.folder for part in _node_parts(repo)]


def _node_roots(repo: Path) -> tuple[Root, ...]:
    return ownership_roots(repo, (discovery.PROJECT_FILE,), discovery.workspaces, load_state(repo).skip)


def install_folders(repo: Path) -> list[str]:
    parts = _node_parts(repo)
    return sorted({lock for part in parts if (lock := lock_folder(repo, part.folder, parts)) is not None})


def configuration_loader_folders(repo: Path) -> list[str]:
    parts = _node_parts(repo)
    return sorted({lock for part in parts if needs_loader(repo, part) and (lock := lock_folder(repo, part.folder, parts)) is not None})


def lock_folder(repo: Path, folder: str, parts: tuple[Part, ...] | None = None) -> str | None:
    if (repo / folder / LOCKFILE).is_file():
        return folder
    snapshot = _node_parts(repo) if parts is None else parts
    part = next((part for part in snapshot if part.folder == folder), Part(folder, "node", ""))
    if part.workspace and (repo / part.workspace / LOCKFILE).is_file():
        return part.workspace
    return None


def biome_config(repo: Path, folder: str) -> bool:
    return "lint" in resolve_settings(repo, part_at(repo, folder))


def coverage(repo: Path) -> Finding | None:
    parts = _node_parts(repo)
    found = _node_roots(repo)
    node = [root.folder for root in found if root.language == "node" and has_sources(repo, root, found)]
    planned = {one.folder for one in plans(repo, parts=parts)}
    missing = [
        root.folder
        for root in found
        if root.folder in node and not (root.folder in planned or (root.members and set(root.members).issubset(planned)))
    ]
    if missing:
        return failing(
            f"Node roots {', '.join(missing)} have no gate plan",
            "apply the Node module declarations with their own or enclosing workspace pnpm lockfile and render the gate",
            FixedBy.OWNER,
        )
    return None


@walk_cache()
def plans(
    repo: Path, *, parts: tuple[Part, ...] | None = None, discover: Callable[[Path], tuple[Part, ...]] = _node_parts
) -> tuple[NodePlan, ...]:
    snapshot = discover(repo) if parts is None else parts
    memo = walk_memo()
    key = (f"node-plans:{snapshot!r}", repo)
    known = None if memo is None else memo.get(key)
    if isinstance(known, _NodePlans):
        return known.value
    found = _node_gate_plans(repo, snapshot)
    if memo is not None:
        memo[key] = _NodePlans(found)
    return found


@dataclass(frozen=True)
class _NodePlans:
    value: tuple[NodePlan, ...]


def _node_gate_plans(repo: Path, parts: tuple[Part, ...]) -> tuple[NodePlan, ...]:
    out = []
    audited: set[str] = set()
    indexed = {part.folder: part for part in parts}
    folders = sorted(indexed)
    names: dict[str, str] = {}
    builds = build_claims.claims(repo)
    for folder in folders:
        name = module_paths.module_name(folder)
        if folder != "." and name in names:
            message = f"Node parts {names[name]!r} and {folder!r} are both named {name!r}; rename one folder"
            raise ValueError(message)
        names[name] = folder
    for folder in folders:
        lock = lock_folder(repo, folder, parts)
        if lock is None:
            continue
        build = builds.get(folder, "")
        chosen = _recipes(
            repo,
            repo / folder,
            module=folder != ".",
            build=os.path.relpath(build, folder) if build else "",
            context=(lock, resolve_settings(repo, indexed[folder])),
        )
        chosen = [(slot, recipe) for slot, recipe in chosen if slot != "dep-audit" or lock not in audited]
        audited.add(lock)
        out.append(_planned_part(repo, indexed[folder], (lock, install_files(repo, lock, parts)), build, chosen))
    return tuple(out)


def _planned_part(repo: Path, part: Part, installation: tuple[str, tuple[str, ...]], build: str, chosen: list[tuple[str, str]]) -> NodePlan:
    folder = part.folder
    lock, files = installation
    install = _install("ui-install" if folder == "." else "install", os.path.relpath(repo / lock, repo / folder), files)
    body = "\n\n".join([install, *(recipe for _, recipe in chosen)]) + "\n"
    stepped = [slot for slot, _ in chosen if slot not in RELEASE_ONLY and not (slot == "build" and build)]
    settings = resolve_settings(repo, part)
    inputs = tuple(config.path for config in settings.configs.values() if config.origin == "workspace")
    if folder == ".":
        return NodePlan(
            folder,
            tuple(f"ui-{slot}" for slot in stepped),
            {NODE_PART: _HEADER + "\n" + body},
            build=build,
            lock_folder=lock,
            config_inputs=inputs,
        )
    name = module_paths.module_name(folder)
    mod_path = os.path.relpath(module_paths.module_justfile(folder), FOLDER)
    mod = (
        "# Rendered by `blueprint gate render` -- never edit. Declares the node folder's just module; its recipes are "
        f"`{name}::<recipe>`.\n# The path is explicit: a bare `mod {name}` in an imported file resolves next to that file.\n"
        f"mod {name} '{mod_path}'\n"
    )
    steps = tuple(f"{name}::{slot}" for slot in stepped)
    return NodePlan(
        folder,
        steps,
        {NODE_PART: mod, module_paths.module_body_path(folder): _module_body(repo, folder, body)},
        module=name,
        build=build,
        lock_folder=lock,
        config_inputs=inputs,
    )


def _module_body(repo: Path, folder: str, body: str) -> str:
    declared = next((m for m in load_state(repo).modules if m.path == folder and m.stack == "node"), None)
    composed = snippets.text(repo, declared) if declared else ""
    mine = repo / module_paths.module_justfile(folder)
    own = mine.is_file() and gate_graph.SCRIPT_INTERPRETER_DECLARED.search(_without_comments(mine.read_text(encoding="utf-8")))
    setting = "" if own else f"{gate_graph.SCRIPT_INTERPRETER}\n\n"
    body = _MODULE_HEADER.format(name=module_paths.module_name(folder), folder=folder) + f"\n{setting}" + body
    return body + (f"\n{composed}\n" if composed else "")


def _without_comments(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def _uv_run(repo: Path, root: Path) -> str:
    py = python_stack_folder(repo)
    if py == ".":
        return "uv run"
    return f"uv run --project {shlex.quote(os.path.relpath((repo / py).resolve(), root.resolve()))}"


def _has(root: Path, *names: str) -> bool:
    return any((root / name).is_file() for name in names)


_TYPOS_CONFIGS = (typos_tool.PLAIN, typos_tool.UNDERSCORE, ".typos.toml")


def _typos_command(repo: Path, root: Path) -> str | None:
    top = repo.resolve()
    for folder in (root.resolve(), *root.resolve().parents):
        if _has(folder, *_TYPOS_CONFIGS):
            return "typos"
        if folder == top:
            break
    for name in _TYPOS_CONFIGS:
        if (top / ".config" / name).is_file():
            return f"typos --config {shlex.quote(os.path.relpath(top / '.config' / name, root.resolve()))}"
    return None


def _spelling_recipe(repo: Path, root: Path, name: str, install: str) -> str | None:
    if typos := _typos_command(repo, root):
        return f"# typos over the folder, with the repo's committed config.\n[group('gate')]\n{name}:\n    {typos}"
    if codespell_tool.configured(root):
        command = f"{_uv_run(repo, root)} python -I -m blueprint gate spell"
        return f"# codespell over the folder, with its committed config.\n[group('gate')]\n{name}: {install}\n    {command}"
    return None


def install_files(repo: Path, lock: str, parts: tuple[Part, ...] | None = None) -> tuple[str, ...]:
    parts = _node_parts(repo) if parts is None else parts
    if [part.folder for part in parts if lock_folder(repo, part.folder, parts) == lock] == [lock]:
        return ()
    members = tuple(part.folder for part in parts if part.workspace == lock)
    return ("pnpm-workspace.yaml", *(f"{os.path.relpath(repo / member, repo / lock)}/package.json" for member in members))


def install_function(files: tuple[str, ...] = ()) -> str:
    inputs = shlex.join((LOCKFILE, "package.json", *files))
    return _INSTALL_FUNCTION.read_text(encoding="utf-8").replace("@NODE_INSTALL@", INSTALL).replace("@NODE_INPUTS@", inputs).rstrip("\n")


def workspace_install(text: str, files: dict[str, tuple[str, ...]]) -> str:
    shared = {folder: paths for folder, paths in files.items() if paths}
    if not shared:
        return text
    cases = "\n".join(
        f"        {shlex.quote(folder)})\n"
        + "\n".join(f"            {line}" for line in install_function(paths).splitlines())
        + "\n            ;;"
        for folder, paths in shared.items()
    )
    call = 'node_install "workspace-init: pnpm install $1"'
    text = text.replace(
        f'install_in() ( cd "$1" && {call} )',
        f'install_in() (\n    cd "$1"\n    case "$1" in\n{cases}\n    esac\n    {call}\n)',
    )
    inputs = sorted({os.path.normpath(f"{folder}/{path}") for folder, paths in shared.items() for path in paths})
    stamp = f'extra_stamp=$(for f in {shlex.join(inputs)}; do [ -f "$f" ] && cat "$f"; done | cksum)'
    return text.replace("bead_db=0", f'{stamp}\nstamp="$stamp $extra_stamp"\nbead_db=0')


def _install(name: str, folder: str = ".", files: tuple[str, ...] = ()) -> str:
    body = "\n".join(f"    {line}" for line in install_function(files).splitlines())
    if folder != ".":
        body = f"    cd {shlex.quote(folder)}\n{body}"
    return f"""# The node packages from the frozen lockfile. The gate starts every step at once and each needs them, so the first
# caller takes a lock (mkdir is atomic; macOS has no flock) holding its pid and the rest wait for it. "Installed" is a stamp keyed on
# the lockfile, written only after the install succeeds: a half-filled or crashed install is run again. A lock whose
# owner is dead is reclaimed; a wait longer than BLUEPRINT_INSTALL_WAIT seconds (default 600) fails naming the lock and its holder;
# after BLUEPRINT_INSTALL_NOTICE seconds (default 10) it says it waits.
[private]
[script]
{name}:
{body}
    node_install {name}"""


def vite_folders(repo: Path) -> list[str]:
    return [f for f in node_folders(repo) if _has(repo / f, *VITE_CONFIGS)]


def _quoted(path: str) -> str:
    return "'" + path.replace("'", "'\\''") + "'"


def _vite_runner(repo: Path, root: Path, build: str) -> str:
    if _has(root, *VITE_CONFIGS):
        return RUN
    output = os.path.relpath(root / build, repo)
    producers = {e.producer for e in node_output_evidence.discover(repo) if e.output == output and not e.problem}
    if len(producers) != 1:
        return ""
    folder = os.path.relpath(repo / producers.pop(), root)
    return f"pnpm --dir {_quoted(folder)} exec"


def _vite_build(runner: str, build: str) -> str:
    output = f' --outDir "$PWD"/{_quoted(build)}' if build and runner != RUN else ""
    return f"{runner} vite build{output}"


def _recipes(repo: Path, root: Path, *, module: bool, build: str, context: tuple[str, NodeSettings]) -> list[tuple[str, str]]:
    install = "install" if module else "ui-install"
    lock, settings = context

    def command_recipe(slot: str, doc: str, command: str) -> tuple[str, str]:
        name = slot if module else f"ui-{slot}"
        return slot, f"# {doc}\n[group('gate')]\n{name}: {install}\n    {command}"

    def judged(step: str) -> str:
        return f"{_uv_run(repo, root)} python -I -m blueprint gate folder-{step} --repo {shlex.quote(os.path.relpath(repo, root))}"

    out: list[tuple[str, str]] = []
    if node_openapi.enrolled(root):
        out.append(command_recipe("openapi", "Regenerate OpenAPI and compare bytes, restoring the artifact afterwards.", judged("openapi")))
    if "lint" in settings:
        doc = "Biome over the folder, the floor's rules and versions, the comment ban; findings frozen per rule and file only shrink."
        out.append(command_recipe("lint", doc, judged("lint")))
    if spell := _spelling_recipe(repo, root, "spell" if module else "ui-spell", install):
        out.append(("spell", spell))
    if (config := settings.configs.get("types")) is not None and config.origin == "local":
        out.append(
            command_recipe("types", "tsc over the folder, nothing emitted; findings frozen per code and file only shrink.", judged("types"))
        )
    if command := settings_commands.unused_command(repo, root, settings, _uv_run(repo, root)):
        out.append(command_recipe("deps", "knip: no unused or unlisted dependency, no unused export.", command))
    if command := settings_commands.architecture_command(repo, root, settings, _uv_run(repo, root)):
        out.append(command_recipe("arch", "dependency-cruiser: the layering rules of the folder's config.", command))
    if settings.tests_available:
        out.extend(_node_gate_test_recipes(_uv_run(repo, root), settings, command_recipe))
    out.append(_node_gate_audit_recipe(repo, root, module=module, lock=lock))
    if vite := _vite_runner(repo, root, build):
        out.extend(_node_gate_build_recipes(root, build, vite, command_recipe, module=module))
    return out


def _node_gate_test_recipes(
    runner: str,
    settings: NodeSettings,
    recipe: Callable[[str, str, str], tuple[str, str]],
) -> list[tuple[str, str]]:
    planner = f"{runner} python -I -m blueprint.node_test" + (" --coverage" if settings.coverage_requested else "")
    doc = "vitest, headless, run once: the test files the change reaches (`vitest related`, no coverage), every one when it cannot tell."
    return [
        recipe("test", doc, planner),
        recipe("test-all", "The release gate's `test`: every vitest file, with the coverage floor.", f"GATE_BACKGROUND=1 {planner} --all"),
    ]


def _node_gate_audit_recipe(repo: Path, root: Path, *, module: bool, lock: str) -> tuple[str, str]:
    name = "dep-audit" if module else "ui-dep-audit"
    doc = "# No locked dependency has a known vulnerability at or above the floor, except those .config/dep-audit/node.toml allows."
    audit_command = f"{_uv_run(repo, root)} python -I -m blueprint.node_audit --repo {shlex.quote(os.path.relpath(repo, root))}"
    lock_arg = "" if root == repo / lock else f" --folder {shlex.quote(os.path.relpath(repo / lock, root))}"
    return "dep-audit", f"{doc}\n[group('gate')]\n{name}:\n    {audit_command + lock_arg}"


def _node_gate_build_recipes(
    root: Path,
    build: str,
    vite: str,
    recipe: Callable[[str, str, str], tuple[str, str]],
    *,
    module: bool,
) -> list[tuple[str, str]]:
    out = [
        recipe(
            "build",
            "vite build: the app, into the folder the Vite config names (the developer's recipe when the build is committed).",
            _vite_build(vite, build),
        )
    ]
    if build:
        name = "build-check" if module else "ui-build-check"
        fix = f"just {root.name}::build" if module else "just ui-build"
        install = "install" if module else "ui-install"
        body = (
            "# Rebuild into a temp folder and diff it against the committed build folder: a stale build fails the gate, not a deploy.\n"
            f"[group('gate')]\n[script]\n{name}: {install}\n"
            f'    built="$(mktemp -d)"\n    trap \'rm -rf "$built"\' EXIT\n'
            f'    {vite} vite build --outDir "$built" --emptyOutDir --logLevel error\n'
            f'    diff -r "$built" {_quoted(build)} >/dev/null || {{ echo "{name}: stale build -- run {fix}" >&2; exit 1; }}'
        )
        out.append(("build-check", body))
    return out
