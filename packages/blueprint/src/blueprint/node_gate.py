"""The node stack's gate steps, rendered from the tool configs a folder commits (`blueprint gate render`).

Hand-written first for a `ui/` folder: Biome, tsc, knip, dependency-cruiser and vitest, behind one locked install. The tool is the
repo's choice, read from its config file: a folder with no `biome.json` gets no `lint`, one with ESLint is left to its own recipe.
A folder below the root is a just module named after it (shelf-zc4m.2): the steps are `<folder>::<slot>` (`ui::arch` is the node twin of
python's `arch`: both are the layering check, over different languages), the recipes run in the folder, and `<folder>/mod.just` is the
repo's own file that imports the rendered body and holds its custom recipes. A node folder at the repo root has no module: flat
`ui-<slot>` recipes, as before.
One folder gets the set: the first declared node `[[module]]` with a lockfile.
"""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import gate_graph, snippets
from blueprint.parts_folder import FOLDER
from blueprint.profile import load_state, python_stack_folder
from blueprint.tools import biome as biome_tool
from blueprint.tools import knip as knip_tool
from blueprint.tools import typescript as typescript_tool
from blueprint.tools import typos as typos_tool

if TYPE_CHECKING:
    from pathlib import Path

# The one package manager of a node stack (owner decision 2026-11-28, shelf-l73f): pnpm. npm and yarn lockfiles render nothing;
# the `tools.pnpm-only` row fails them with the fix.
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
RELEASE_ONLY = ("test-all",)  # a recipe, never a step of `check`: the release gate's whole form of `test`
# The default-input keys of the flat names (`step_inputs.toml`); a module's steps take the same globs under `<module>::<slot>`.
INPUT_STEPS = tuple(f"ui-{slot}" for slot in SLOTS)
NODE_PART = f"{FOLDER}/node.just"


@dataclass(frozen=True)
class NodePlan:
    """The node folder's rendered parts: the folder, the steps `check` runs, each part's text by path, and the module (empty when flat)."""

    folder: str
    steps: tuple[str, ...]
    files: dict[str, str]
    module: str = ""
    build: str = ""  # the committed build folder the module declares (repo-relative), "" when none

    @property
    def whole(self) -> dict[str, str]:
        """The release gate's step in place of a step (`ui::test` runs as `ui::test-all`): every test, with the coverage floor."""
        return {step: f"{step}-all" for step in self.steps if step.rsplit("::", 1)[-1] in {"test", "ui-test"}}

    @property
    def inputs_keys(self) -> dict[str, str]:
        """The default-input key (`ui-lint`) of each step this plan renders (`ui::lint`)."""
        return {f"ui-{step.rsplit('::', 1)[-1].removeprefix('ui-')}": step for step in self.steps}


def module_name(folder: str) -> str:
    """The just module of a node folder below the root: the folder's own name (`frontend`, or `ui` for `apps/ui`)."""
    return PurePosixPath(folder).name


def module_body_path(folder: str) -> str:
    return f"{FOLDER}/modules/{module_name(folder)}.just"


def module_justfile(folder: str) -> str:
    """The repo's own file of the module, which `blueprint gate render` creates once: it imports the rendered body."""
    return f"{folder}/mod.just"


def module_import(folder: str) -> str:
    """The line of `<folder>/mod.just` that pulls the rendered body in (the path is relative to that file)."""
    return f"import '{os.path.relpath(module_body_path(folder), folder)}'"


def node_folders(repo: Path) -> list[str]:
    """The folders the node stack renders for: the `[[module]]` entries of stack node, and only those (shelf-zc4m.6, owner decision
    2026-12-03: no detection fallback; `gate.module-declared` fails a node folder nobody declared)."""
    return sorted(m.path for m in load_state(repo).modules if m.stack == "node")


def install_folders(repo: Path) -> list[str]:
    """The declared node folders that hold a lockfile: where a fresh clone runs `INSTALL` before any step (the recipes' own install)."""
    return [f for f in node_folders(repo) if (repo / f / LOCKFILE).is_file()]


def plan(repo: Path) -> NodePlan | None:
    """The node steps for this repo, or None when no node folder has a lockfile or a configured tool."""
    for folder in node_folders(repo):
        if not (repo / folder / LOCKFILE).is_file():
            continue
        module = folder != "."
        build = next((m.build for m in load_state(repo).modules if m.path == folder), "")
        chosen = _recipes(
            repo, repo / folder, "." if module else folder, module=module, build=os.path.relpath(build, folder) if build else ""
        )
        if not chosen:
            continue
        install = _install("." if module else folder, "install" if module else "ui-install")
        body = "\n\n".join([install, *(recipe for _, recipe in chosen)]) + "\n"
        # `test-all` is the release gate's form; with a committed build, `build-check` is the step and `build` the developer's recipe.
        stepped = [slot for slot, _ in chosen if slot not in RELEASE_ONLY and not (slot == "build" and build)]
        if not module:
            return NodePlan(folder, tuple(f"ui-{slot}" for slot in stepped), {NODE_PART: _HEADER + "\n" + body}, build=build)
        name = module_name(folder)
        mod_path = os.path.relpath(module_justfile(folder), FOLDER)
        mod = (
            "# Rendered by `blueprint gate render` -- never edit. Declares the node folder's just module; its recipes are "
            f"`{name}::<recipe>`.\n# The path is explicit: a bare `mod {name}` in an imported file resolves next to that file.\n"
            f"mod {name} '{mod_path}'\n"
        )
        # A module has settings of its own: the root's `script-interpreter` does not reach its `[script]` recipes.
        declared = next(m for m in load_state(repo).modules if m.path == folder)
        composed = snippets.text(repo, declared)
        # A module has settings of its own: the root's `script-interpreter` does not reach its `[script]` recipes.
        mine = repo / module_justfile(folder)
        own = mine.is_file() and gate_graph.SCRIPT_INTERPRETER_DECLARED.search(_without_comments(mine.read_text(encoding="utf-8")))
        setting = "" if own else f"{gate_graph.SCRIPT_INTERPRETER}\n\n"  # just rejects a second one in the module
        body = _MODULE_HEADER.format(name=name, folder=folder) + f"\n{setting}" + body
        body += f"\n{composed}\n" if composed else ""
        steps = tuple(f"{name}::{slot}" for slot in stepped)
        return NodePlan(folder, steps, {NODE_PART: mod, module_body_path(folder): body}, name, build)
    return None


def _without_comments(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def inputs_folder(folder: str) -> str:
    """The glob of everything under the folder: `ui/*`, or `*` for a folder at the repo root."""
    return "*" if folder == "." else f"{folder}/*"


def _in(folder: str, command: str) -> str:
    return command if folder == "." else f"cd {shlex.quote(folder)} && {command}"


def _uv_run(repo: Path, root: Path) -> str:
    """`uv run` for a recipe that runs in `root`: it names the Python project by its path from there.

    A module recipe runs in the node folder, so a Python folder beside it is `../backend`, not the repo-root `backend` the gate's
    other recipes use. With Python at the repo root no project is named: `uv` finds it in a parent folder.
    """
    py = python_stack_folder(repo)
    if py == ".":
        return "uv run"
    return f"uv run --project {shlex.quote(os.path.relpath((repo / py).resolve(), root.resolve()))}"


def _has(root: Path, *names: str) -> bool:
    return any((root / name).is_file() for name in names)


_TYPOS_CONFIGS = (typos_tool.PLAIN, typos_tool.UNDERSCORE, ".typos.toml")


def _typos_command(repo: Path, root: Path) -> str | None:
    """How to run `typos` over the folder, or None when no config is committed.

    A config in the folder or any folder above it up to the repo root is found by `typos` itself, so the bare command. One in the
    repo's `.config/` (where the layout rule `layout.root-files-in-config` puts it) is passed with `--config`, relative to the folder.
    """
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


def _package_mentions(root: Path, word: str) -> bool:
    package = root / "package.json"
    return package.is_file() and word in package.read_text()


def _install(folder: str, name: str) -> str:
    lock = f"{folder}/.node-install.lock" if folder != "." else ".node-install.lock"
    modules = f"{folder}/node_modules" if folder != "." else "node_modules"
    run = INSTALL if folder == "." else f"( cd {shlex.quote(folder)} && {INSTALL} )"
    return f"""# The node packages, installed once from the frozen lockfile. The gate starts every step at once and each needs them, so a
# fresh clone would run several installs into one folder: the first takes a lock (mkdir is atomic; macOS has no flock) holding its
# pid, the rest wait for it, then find the packages there. The lock is an absolute path, released on any exit; one whose owner is dead
# is reclaimed; a wait longer than BLUEPRINT_INSTALL_WAIT seconds (default 600) fails naming the lock and its holder;
# after BLUEPRINT_INSTALL_NOTICE seconds (default 10) it says it waits.
[private]
[script]
{name}:
    root="$PWD"
    lock="$root/{lock}"
    [ -d "$root/{modules}" ] && exit 0
    limit="${{BLUEPRINT_INSTALL_WAIT:-600}}"
    waited=0
    until mkdir "$lock" 2>/dev/null; do
        holder="$(cat "$lock/pid" 2>/dev/null || true)"
        if [ -n "$holder" ] && ! kill -0 "$holder" 2>/dev/null; then
            echo "{name}: reclaiming $lock, its holder pid $holder is dead" >&2
            rm -rf "$lock"
            continue
        fi
        if [ "$waited" -ge "$limit" ]; then
            echo "{name}: waited ${{limit}}s for $lock, held by pid ${{holder:-unknown}}; delete it if no install runs" >&2
            exit 1
        fi
        if [ "$waited" -eq "${{BLUEPRINT_INSTALL_NOTICE:-10}}" ]; then
            echo "{name}: waiting for $lock, held by pid ${{holder:-unknown}}; fails after ${{limit}}s" >&2
        fi
        waited=$((waited + 1))
        sleep 1
    done
    trap 'rm -rf "$lock"' EXIT
    echo "$$" > "$lock/pid"
    [ -d "$root/{modules}" ] || {run}"""


_VITE_CONFIGS = tuple(f"vite.config.{ext}" for ext in ("ts", "js", "mts", "mjs", "cts", "cjs"))


def vite_folders(repo: Path) -> list[str]:
    """The declared node folders that hold a `vite.config.*`: the folders `.npmrc` hygiene and the build recipes concern."""
    return [f for f in node_folders(repo) if _has(repo / f, *_VITE_CONFIGS)]


def _quoted(path: str) -> str:
    return "'" + path.replace("'", "'\\''") + "'"


def _recipes(repo: Path, root: Path, folder: str, *, module: bool, build: str = "") -> list[tuple[str, str]]:
    """`(slot, recipe text)` of each tool the folder configures; a module's recipes are the bare slot, a flat folder's `ui-<slot>`."""
    install = "install" if module else "ui-install"

    def command_recipe(slot: str, doc: str, command: str) -> tuple[str, str]:
        name = slot if module else f"ui-{slot}"
        return slot, f"# {doc}\n[group('gate')]\n{name}: {install}\n    {_in(folder, command)}"

    def recipe(slot: str, doc: str, command: str) -> tuple[str, str]:
        return command_recipe(slot, doc, f"{RUN} {command}")

    out: list[tuple[str, str]] = []
    if _has(root, biome_tool.JSON, biome_tool.JSONC):
        out.append(recipe("lint", "Biome over the folder (format and lint), warnings failing too.", f"{biome_tool.CI} ."))
    if typos := _typos_command(repo, root):
        # No install: typos is a mise-pinned binary, not a node package; it reads its config from the folder upward.
        name = "spell" if module else "ui-spell"
        doc = "# typos over the folder, with the repo's committed config."
        out.append(("spell", f"{doc}\n[group('gate')]\n{name}:\n    {_in(folder, typos)}"))
    if _has(root, typescript_tool.TSCONFIG):
        out.append(recipe("types", "tsc over the folder, nothing emitted.", "tsc --noEmit"))
    if _has(root, knip_tool.JSON, knip_tool.JSONC) or _package_mentions(root, '"knip"'):
        out.append(recipe("deps", "knip: no unused or unlisted dependency, no unused export.", "knip"))
    if _has(root, ".dependency-cruiser.cjs", ".dependency-cruiser.js", ".dependency-cruiser.mjs"):
        config = next(n for n in (".dependency-cruiser.cjs", ".dependency-cruiser.js", ".dependency-cruiser.mjs") if (root / n).is_file())
        target = "src" if (root / "src").is_dir() else "*.js"
        out.append(
            recipe("arch", "dependency-cruiser: the layering rules of the folder's config.", f"depcruise {target} --config {config}")
        )
    if _package_mentions(root, "vitest"):
        coverage = " --coverage" if _package_mentions(root, "coverage") else ""
        planner = f"{_uv_run(repo, root)} python -I -m blueprint.node_test{coverage}"
        doc = (
            "vitest, headless, run once: the test files the change reaches (`vitest related`, no coverage), every one when it cannot tell."
        )
        out.append(command_recipe("test", doc, planner))
        whole = command_recipe("test-all", "The release gate's `test`: every vitest file, with the coverage floor.", f"{planner} --all")
        out.append(whole)
    # No config file picks this one: the lockfile the folder is rendered for is the whole condition. It needs no install (pnpm audit reads
    # the lockfile), so it does not wait for one; the repo root is where the repo's dated exceptions live.
    name = "dep-audit" if module else "ui-dep-audit"
    doc = "# No locked dependency has a known vulnerability at or above the floor, except those .config/dep-audit/node.toml allows."
    repo_root = os.path.relpath(repo.resolve(), root.resolve())
    audit = f"{_uv_run(repo, root)} python -I -m blueprint.node_audit --repo {shlex.quote(repo_root)}"
    out.append(("dep-audit", f"{doc}\n[group('gate')]\n{name}:\n    {_in(folder, audit)}"))
    if _has(root, *_VITE_CONFIGS):
        out.append(
            recipe(
                "build",
                "vite build: the app, into the folder the Vite config names (the developer's recipe when the build is committed).",
                "vite build",
            )
        )
        if build:
            name = "build-check" if module else "ui-build-check"
            fix = f"just {root.name}::build" if module else "just ui-build"
            body = (
                "# Rebuild into a temp folder and diff it against the committed build folder: a stale build fails the gate, not a deploy.\n"
                f"[group('gate')]\n[script]\n{name}: {install}\n"
                f'    built="$(mktemp -d)"\n    trap \'rm -rf "$built"\' EXIT\n'
                f'    {RUN} vite build --outDir "$built" --emptyOutDir --logLevel error\n'
                f'    diff -r "$built" {_quoted(build)} >/dev/null || {{ echo "{name}: stale build -- run {fix}" >&2; exit 1; }}'
            )
            out.append(("build-check", body))
    return out
