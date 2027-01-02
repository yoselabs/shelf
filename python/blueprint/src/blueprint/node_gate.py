from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from blueprint import gate_graph, snippets
from blueprint.model import Finding, FixedBy, failing
from blueprint.parts_folder import FOLDER
from blueprint.profile import load_state, python_stack_folder
from blueprint.projects import has_sources, roots
from blueprint.stacks.node import node_openapi, node_output_evidence
from blueprint.stacks.node.tools import biome as biome_tool
from blueprint.stacks.node.tools import knip as knip_tool
from blueprint.stacks.node.tools import typescript as typescript_tool
from blueprint.tools import codespell as codespell_tool
from blueprint.tools import typos as typos_tool

LOCKFILE = "pnpm-lock.yaml"
INSTALL = "pnpm install --frozen-lockfile"
RUN = "pnpm exec"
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
_INSTALL_FUNCTION = Path(__file__).resolve().parent / "stacks" / "node" / "data" / "node-install"


@dataclass(frozen=True)
class NodePlan:
    folder: str
    steps: tuple[str, ...]
    files: dict[str, str]
    module: str = ""
    build: str = ""
    lock_folder: str = "."

    @property
    def whole(self) -> dict[str, str]:
        return {step: f"{step}-all" for step in self.steps if step.rsplit("::", 1)[-1] in {"test", "ui-test"}}

    @property
    def inputs_keys(self) -> dict[str, str]:
        return {f"ui-{step.rsplit('::', 1)[-1].removeprefix('ui-')}": step for step in self.steps}

    @property
    def shared_inputs(self) -> list[str]:
        if self.folder == self.lock_folder:
            return []
        prefix = "" if self.lock_folder == "." else f"{self.lock_folder}/"
        return [prefix + name for name in (LOCKFILE, "package.json", "pnpm-workspace.yaml", ".npmrc", "knip.*", "biome.json*")]


def module_name(folder: str) -> str:
    return PurePosixPath(folder).name.lstrip(".")


def module_body_path(folder: str) -> str:
    return f"{FOLDER}/modules/{module_name(folder)}.just"


def module_justfile(folder: str) -> str:
    return f"{folder}/mod.just"


def module_import(folder: str) -> str:
    return f"import '{os.path.relpath(module_body_path(folder), folder)}'"


def node_folders(repo: Path) -> list[str]:
    return sorted(m.path for m in load_state(repo).modules if m.stack == "node")


def install_folders(repo: Path) -> list[str]:
    return sorted({lock for folder in node_folders(repo) if (lock := lock_folder(repo, folder)) is not None})


def lock_folder(repo: Path, folder: str) -> str | None:
    if (repo / folder / LOCKFILE).is_file():
        return folder
    return next(
        (
            root.folder
            for root in roots(repo, load_state(repo).skip)
            if root.language == "node" and folder in root.members and (repo / root.folder / LOCKFILE).is_file()
        ),
        None,
    )


def biome_config(repo: Path, folder: str) -> bool:
    lock = lock_folder(repo, folder)
    return any(
        _has(parent, *biome_tool.FILES)
        for parent in (repo / folder, *(repo / folder).parents)
        if parent.is_relative_to(repo) and (lock is None or parent.is_relative_to(repo / lock))
    )


def coverage(repo: Path) -> Finding | None:
    found = roots(repo, load_state(repo).skip)
    node = [root.folder for root in found if root.language == "node" and has_sources(repo, root, found)]
    planned = {one.folder for one in plans(repo)}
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


def plans(repo: Path) -> tuple[NodePlan, ...]:
    out = []
    audited: set[str] = set()
    for folder in node_folders(repo):
        lock = lock_folder(repo, folder)
        if lock is None:
            continue
        build = next((m.build for m in load_state(repo).modules if m.path == folder and m.stack == "node"), "")
        chosen = _recipes(
            repo,
            repo / folder,
            module=folder != ".",
            build=os.path.relpath(build, folder) if build else "",
            lock=lock,
        )
        chosen = [(slot, recipe) for slot, recipe in chosen if slot != "dep-audit" or lock not in audited]
        audited.add(lock)
        out.append(_planned_part(repo, folder, lock, build, chosen))
    return tuple(out)


def _planned_part(repo: Path, folder: str, lock: str, build: str, chosen: list[tuple[str, str]]) -> NodePlan:
    install = _install("ui-install" if folder == "." else "install", os.path.relpath(repo / lock, repo / folder), install_files(repo, lock))
    body = "\n\n".join([install, *(recipe for _, recipe in chosen)]) + "\n"
    stepped = [slot for slot, _ in chosen if slot not in RELEASE_ONLY and not (slot == "build" and build)]
    if folder == ".":
        return NodePlan(folder, tuple(f"ui-{slot}" for slot in stepped), {NODE_PART: _HEADER + "\n" + body}, build=build, lock_folder=lock)
    name = module_name(folder)
    mod_path = os.path.relpath(module_justfile(folder), FOLDER)
    mod = (
        "# Rendered by `blueprint gate render` -- never edit. Declares the node folder's just module; its recipes are "
        f"`{name}::<recipe>`.\n# The path is explicit: a bare `mod {name}` in an imported file resolves next to that file.\n"
        f"mod {name} '{mod_path}'\n"
    )
    steps = tuple(f"{name}::{slot}" for slot in stepped)
    return NodePlan(folder, steps, {NODE_PART: mod, module_body_path(folder): _module_body(repo, folder, body)}, name, build, lock)


def _module_body(repo: Path, folder: str, body: str) -> str:
    declared = next(m for m in load_state(repo).modules if m.path == folder and m.stack == "node")
    composed = snippets.text(repo, declared)
    mine = repo / module_justfile(folder)
    own = mine.is_file() and gate_graph.SCRIPT_INTERPRETER_DECLARED.search(_without_comments(mine.read_text(encoding="utf-8")))
    setting = "" if own else f"{gate_graph.SCRIPT_INTERPRETER}\n\n"
    body = _MODULE_HEADER.format(name=module_name(folder), folder=folder) + f"\n{setting}" + body
    return body + (f"\n{composed}\n" if composed else "")


def _without_comments(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def inputs_folder(folder: str) -> str:
    return "*" if folder == "." else f"{folder}/*"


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


def _package_mentions(root: Path, word: str) -> bool:
    package = root / "package.json"
    return package.is_file() and word in package.read_text()


def install_files(repo: Path, lock: str) -> tuple[str, ...]:
    if [folder for folder in node_folders(repo) if lock_folder(repo, folder) == lock] == [lock]:
        return ()
    members = next((root.members for root in roots(repo, load_state(repo).skip) if root.folder == lock and root.language == "node"), ())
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


_VITE_CONFIGS = tuple(f"vite.config.{ext}" for ext in ("ts", "js", "mts", "mjs", "cts", "cjs"))
_VITEST_CONFIGS = tuple(name.replace("vite.", "vitest.", 1) for name in _VITE_CONFIGS)


def vite_folders(repo: Path) -> list[str]:
    return [f for f in node_folders(repo) if _has(repo / f, *_VITE_CONFIGS)]


def _quoted(path: str) -> str:
    return "'" + path.replace("'", "'\\''") + "'"


def _vite_runner(repo: Path, root: Path, build: str) -> str:
    if _has(root, *_VITE_CONFIGS):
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


def _recipes(repo: Path, root: Path, *, module: bool, build: str = "", lock: str = ".") -> list[tuple[str, str]]:
    install = "install" if module else "ui-install"

    def command_recipe(slot: str, doc: str, command: str) -> tuple[str, str]:
        name = slot if module else f"ui-{slot}"
        return slot, f"# {doc}\n[group('gate')]\n{name}: {install}\n    {command}"

    def recipe(slot: str, doc: str, command: str) -> tuple[str, str]:
        return command_recipe(slot, doc, f"{RUN} {command}")

    repo_root = os.path.relpath(repo.resolve(), root.resolve())

    def judged(step: str) -> str:
        return f"{_uv_run(repo, root)} python -I -m blueprint gate folder-{step} --repo {shlex.quote(repo_root)}"

    out: list[tuple[str, str]] = []
    if node_openapi.enrolled(root):
        out.append(command_recipe("openapi", "Regenerate OpenAPI and compare bytes, restoring the artifact afterwards.", judged("openapi")))
    if biome_config(repo, root.relative_to(repo).as_posix()):
        doc = "Biome over the folder, the floor's rules and versions, the comment ban; findings frozen per rule and file only shrink."
        out.append(command_recipe("lint", doc, judged("lint")))
    if spell := _spelling_recipe(repo, root, "spell" if module else "ui-spell", install):
        out.append(("spell", spell))
    if _has(root, typescript_tool.TSCONFIG):
        out.append(
            command_recipe("types", "tsc over the folder, nothing emitted; findings frozen per code and file only shrink.", judged("types"))
        )
    if unused_code_folder(repo, root, lock) == root:
        out.append(recipe("deps", "knip: no unused or unlisted dependency, no unused export.", "knip"))
    elif unused_code_folder(repo, root, lock) is not None:
        out.append(
            command_recipe(
                "deps",
                "knip: the workspace config, selecting this member.",
                f"cd {shlex.quote(os.path.relpath(repo / lock, root))} && {RUN} knip "
                f"--workspace {shlex.quote(os.path.relpath(root, repo / lock))}",
            )
        )
    if _has(root, ".dependency-cruiser.cjs", ".dependency-cruiser.js", ".dependency-cruiser.mjs"):
        config = next(n for n in (".dependency-cruiser.cjs", ".dependency-cruiser.js", ".dependency-cruiser.mjs") if (root / n).is_file())
        members = any((p.parent / "package.json").is_file() for p in sorted(root.glob("*/src")))
        target = "src" if (root / "src").is_dir() else "./*/src" if members else "./*.js"
        out.append(
            recipe("arch", "dependency-cruiser: the layering rules of the folder's config.", f"depcruise {target} --config {config}")
        )
    if _package_mentions(root, "vitest") or (root != repo / lock and _has(root, *_VITEST_CONFIGS)):
        coverage = " --coverage" if test_coverage(repo, root, lock) else ""
        planner = f"{_uv_run(repo, root)} python -I -m blueprint.node_test{coverage}"
        doc = (
            "vitest, headless, run once: the test files the change reaches (`vitest related`, no coverage), every one when it cannot tell."
        )
        out.append(command_recipe("test", doc, planner))
        whole = command_recipe(
            "test-all", "The release gate's `test`: every vitest file, with the coverage floor.", f"GATE_BACKGROUND=1 {planner} --all"
        )
        out.append(whole)
    name = "dep-audit" if module else "ui-dep-audit"
    doc = "# No locked dependency has a known vulnerability at or above the floor, except those .config/dep-audit/node.toml allows."
    audit_command = f"{_uv_run(repo, root)} python -I -m blueprint.node_audit --repo {shlex.quote(repo_root)}"
    lock_arg = "" if root == repo / lock else f" --folder {shlex.quote(os.path.relpath(repo / lock, root))}"
    out.append(("dep-audit", f"{doc}\n[group('gate')]\n{name}:\n    {audit_command + lock_arg}"))
    if vite := _vite_runner(repo, root, build):
        out.append(
            command_recipe(
                "build",
                "vite build: the app, into the folder the Vite config names (the developer's recipe when the build is committed).",
                _vite_build(vite, build),
            )
        )
        if build:
            name = "build-check" if module else "ui-build-check"
            fix = f"just {root.name}::build" if module else "just ui-build"
            body = (
                "# Rebuild into a temp folder and diff it against the committed build folder: a stale build fails the gate, not a deploy.\n"
                f"[group('gate')]\n[script]\n{name}: {install}\n"
                f'    built="$(mktemp -d)"\n    trap \'rm -rf "$built"\' EXIT\n'
                f'    {vite} vite build --outDir "$built" --emptyOutDir --logLevel error\n'
                f'    diff -r "$built" {_quoted(build)} >/dev/null || {{ echo "{name}: stale build -- run {fix}" >&2; exit 1; }}'
            )
            out.append(("build-check", body))
    return out


def unused_code_folder(repo: Path, root: Path, lock: str) -> Path | None:
    if _has(root, knip_tool.JSON, knip_tool.JSONC) or _package_mentions(root, '"knip"'):
        return root
    workspace = repo / lock
    if root != workspace and (_has(workspace, knip_tool.JSON, knip_tool.JSONC) or _package_mentions(workspace, '"knip"')):
        return workspace
    return None


def test_coverage(repo: Path, root: Path, lock: str) -> bool:
    return _package_mentions(root, "coverage") or (
        root != repo / lock
        and any("coverage" in path.read_text(encoding="utf-8") for name in _VITEST_CONFIGS if (path := root / name).is_file())
    )
