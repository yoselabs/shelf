"""`blueprint gate render`: the justfile parts the blueprint owns, written per detected stack, and the drift check on them.

A repo's gate is its own `justfile` importing `.config/blueprint/base.just` and one
`.config/blueprint/<stack>.just` per stack it has (ADR 0029: `import`, not `mod`). The parts are plain text, rendered from the files under
`just/` and the stacks detected: the same repo gives the same bytes, so
`blueprint gate render --check` fails on any difference between what is committed and what the blueprint would write now. A consumer stops
copying recipe text: it re-renders, and the repo's own `justfile` keeps only what is its own.

Each `.just` part and `step-inputs.toml` have a comment header hashing the final body.
Unedited parts roll forward or are removed when stale;
edited parts refuse render and init before any write. Legacy parts without a hash are adopted silently only if their bytes equal
the current rendered body or an exact known former base render; otherwise their provenance is ambiguous and requires reconciliation,
including stale legacy parts.
Move custom recipes to the repo's own justfile, then remove the reconciled part and render again.

Extension points: `check-extra` in the repo's justfile runs one more thing in the gate; `[tool.blueprint.gate]` in pyproject.toml holds
the repo's paths and extra steps (`gate_py`). A recipe defined there with a rendered name replaces it (`set allow-duplicate-recipes`),
but `gate.recipe-shadowing` fails that unless an `[[override]]` says why (ADR 0033).

Exit codes of the check: 0 current · 1 renderable drift · 2 refusal (reconcile provenance or fix access before rendering).
"""

from __future__ import annotations

import re
import shlex
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import (
    adr_index,
    agents_block,
    agents_docs,
    config,
    gate_graph,
    gate_py,
    guards_gate,
    images_gate,
    module_parts,
    node_gate,
    parts_folder,
    rendered_header,
    values,
    workflows_gate,
    workspace_init,
)
from blueprint.gate_graph import JUSTFILES

if TYPE_CHECKING:
    from collections.abc import Callable
from blueprint.model import walk_cache
from blueprint.profile import detect_stacks, load_state, python_stack_folder
from blueprint.tools import importlinter as importlinter_tool

FOLDER = parts_folder.FOLDER
_TEMPLATES = Path(__file__).resolve().parent / "just"
_STEP_DEFAULTS = Path(__file__).resolve().parent / "step_inputs.toml"
INPUTS_PART = f"{FOLDER}/step-inputs.toml"
_SETTING = "set allow-duplicate-recipes"
_HEADER = (
    "# The gate runner is just (ADR 0023), pinned as the `rust-just` dev dependency: `uv run just check`.\n"
    'set shell := ["bash", "-euo", "pipefail", "-c"]\n'
)

# stack -> (part name, the gate steps it adds to `check`, in order). A stack with no row has no recipes to render.
_STACKS = {
    "python-uv": ("python", ("lint-changed", "typecheck", "deps", "test", "stdlib-shadow", "dep-audit")),
    "python": ("python", ("lint-changed", "typecheck", "deps", "test", "stdlib-shadow")),
    "shell": ("shell", ("scripts",)),
}
# What the release gate runs instead of a step: the whole-history and whole-suite form.
_WHOLE = {
    "size": "size-all",
    "secrets": "secrets-all",
    "test": "test-all",
    "scripts": "scripts-all",
    "lint-changed": "lint",
    "deps": "deps-all",
    "typecheck": "typecheck-all",
}
_COMMON_STEPS = ("blueprint", "secrets")


def _stack_parts(repo: Path) -> list[tuple[str, tuple[str, ...]]]:
    """The stack parts this repo has, in a fixed order, each once."""
    found = [_STACKS[s] for s in detect_stacks(repo, load_state(repo).skip) if s in _STACKS]
    seen: dict[str, tuple[str, ...]] = {}
    for name, steps in found:
        seen.setdefault(name, steps)
    return sorted(seen.items())


def _tasks_recipes(repo: Path) -> str:
    """The tasks board recipes (`tasks`, `tasks-stop`) when the repo tracks work in beads, else nothing."""
    return "\n" + (_TEMPLATES / "tasks.just").read_text() if (repo / ".beads").is_dir() else ""


def _python_folder(repo: Path) -> str:
    """The folder of the Python stack ("." at the root, `backend` below it; ADR 0034), as detection finds it."""
    return python_stack_folder(repo)


_UV_RUN = re.compile(r"\buv run (?!--project)")


def _in_python_folder(rendered: dict[str, str], folder: str) -> dict[str, str]:
    """The parts of a repo whose Python stack lives in `folder` (ADR 0034).

    The Python recipes run in the folder (`[working-directory]`: just resolves it from the justfile's folder, imports included). Every
    other `uv run` stays at the repo root and names the project, so the repo-level steps (`gate_runner`, `blueprint gate blueprint`) use
    the folder's environment: `--project` finds it without changing the directory.
    """
    marker = "[working-directory('@PY@')]\n"
    out: dict[str, str] = {}
    for name, text in rendered.items():
        if folder == ".":
            out[name] = text.replace(marker, "")
        else:
            out[name] = text.replace("@PY@", folder) if marker in text else _UV_RUN.sub(f"uv run --project {shlex.quote(folder)} ", text)
    return out


def _project_name(folder: str) -> str:
    """How the gate names a project folder in its output: the folder, or `root` for the repo root."""
    return "root" if folder == "." else folder


def _label_flags(steps: list[str], whole: list[str], owners: dict[str, str]) -> str:
    """The `--label STEP=PROJECT:STEP` flags and `--invoked-from` (ADR 0036) of the `steps` recipes: empty for one project folder.

    `owners` maps a step to the project folder it judges; every other step is the repo's (`repo:blueprint`). Whole forms of a step
    (`test-all`) share its project.
    """
    if len(set(owners.values())) < 2:
        return ""
    whole_of = {w: s for s, w in zip(steps, whole, strict=False)}
    out = []
    for name in dict.fromkeys([*steps, *whole]):
        folder = owners.get(whole_of.get(name, name))
        out.append(f"--label {name}={_project_name(folder) if folder else 'repo'}:{name} ")
    return "--invoked-from {{ invocation_directory() }} " + "".join(out)


def parts(repo: Path, *, pyproject_text: str | None = None) -> dict[str, str]:
    """`{path relative to the repo: text}` of every part this repo's stacks call for."""
    with walk_cache():  # reads only: the stack folder is asked ~3 times a part, and each ask listed the tree
        return _parts(repo, pyproject_text=pyproject_text)


def _parts(repo: Path, *, pyproject_text: str | None) -> dict[str, str]:
    settings = gate_py.gate(repo) if pyproject_text is None else config.parse_tool(tomllib.loads(pyproject_text))[0].gate
    stack_parts = _stack_parts(repo)
    node = node_gate.plan(repo)
    contracts = _import_contracts(repo, pyproject_text=pyproject_text)
    images = images_gate.render(repo, settings=settings)
    workflows = workflows_gate.render(repo)
    guards = guards_gate.render(repo, pyproject_text=pyproject_text)
    generated = gate_py.generated(repo, settings=settings)
    steps = [
        *_COMMON_STEPS,
        *(step for name, group in stack_parts for step in (*group, *(("arch",) if name == "python" and contracts else ()))),
        *(node.steps if node else ()),
        *((images_gate.STEP,) if images else ()),
        *((workflows_gate.STEP,) if workflows else ()),
        *guards_gate.steps(repo, pyproject_text=pyproject_text),
        *(f"generated-{g.name}" for g in generated),
        *settings.steps,
    ]
    steps = list(dict.fromkeys(steps))
    release = _release_gate(repo, settings)
    node_whole = node.whole if node else {}
    whole: list[str] = [_WHOLE.get(s, node_whole.get(s, s)) for s in steps] if release else []
    base = (_TEMPLATES / "base.just").read_text()
    py_steps = [step for name, group in stack_parts if name == "python" for step in (*group, *(("arch",) if contracts else ()))]
    owners = {**dict.fromkeys(py_steps, _python_folder(repo)), **dict.fromkeys(node.steps if node else (), node.folder if node else ".")}
    base = base.replace("@STEPS@", " ".join(f'"{s}"' for s in steps)).replace("@STEPS_ALL@", " ".join(f'"{s}"' for s in whole))
    base = base.replace("@LABELS@", _label_flags(steps, whole, owners))
    # One `set minimum-version` per gate: the repo's own, when its justfile declares one (just rejects a second).
    own = gate_graph.MINIMUM_VERSION.search(own_recipe_text(repo))
    base = base.replace("@MINIMUM@", "" if own else f"set minimum-version := '{gate_graph.MINIMUM_JUST}'\n\n")
    own_script = gate_graph.SCRIPT_INTERPRETER_DECLARED.search(own_recipe_text(repo))
    base = base.replace("@SCRIPT_INTERPRETER@", "" if own_script else f"{gate_graph.SCRIPT_INTERPRETER}\n\n")
    installs = [
        f"cd {shlex.quote(folder)} && {node_gate.INSTALL}" if folder != "." else node_gate.INSTALL
        for folder in node_gate.node_folders(repo)
        if (repo / folder / node_gate.LOCKFILE).is_file()
    ]
    base = base.replace("@TOOLS@\n", "".join(f"    {line}\n" for line in installs))
    rendered = {f"{FOLDER}/base.just": base + _tasks_recipes(repo)}
    if node:
        rendered.update(node.files)
    rendered.update(module_parts.standalone(repo))
    if images:
        rendered[f"{FOLDER}/images.just"] = images
    if workflows:
        rendered[f"{FOLDER}/workflows.just"] = workflows
    if guards:
        rendered[f"{FOLDER}/guards.just"] = guards
    if generated:
        rendered[f"{FOLDER}/generated.just"] = _generated_part(generated)
    py_folder = _python_folder(repo)
    if inputs := _step_inputs(
        steps,
        node.folder if node else ".",
        generated,
        py_folder,
        node.inputs_keys if node and node.module else None,
        node_build=node.build if node else "",
    ):
        rendered[INPUTS_PART] = inputs
    for name, _ in stack_parts:
        text = (_TEMPLATES / f"{name}.just").read_text()
        rendered[f"{FOLDER}/{name}.just"] = text + (
            "\n" + (_TEMPLATES / "python_arch.just").read_text() if name == "python" and contracts else ""
        )
    if not release:
        rendered = _without_release_recipes(repo, rendered, steps)
    rendered = _in_python_folder(rendered, py_folder)
    if workspace_init.wanted(repo, py_folder):  # after the folder rewrite: the script is no recipe
        rendered[workspace_init.PATH] = workspace_init.render(py_folder)
    if settings.adr_index and adr_index.files(repo):  # after the folder rewrite: the index text is no recipe
        rendered[adr_index.INDEX_PATH] = adr_index.index(repo)
    return rendered_header.just_parts(rendered)


def _generated_inputs(entry: config.Generated) -> list[str]:
    """A `generated-<name>` step's default inputs: its outputs, what it reads and pyproject (the declaration); `*` if none declared."""
    if not entry.reads:
        return ["*"]
    outputs = [f"{o}/*" if not Path(o).suffix else o for o in entry.outputs]
    return [*outputs, *entry.reads, "*pyproject.toml"]


def _needs(entry: config.Generated) -> str:
    """` recipe ...`: the recipes a generated step runs first, as just dependencies (a private one is fine); a non-name is dropped."""
    return "".join(f" {n}" for n in entry.needs if re.fullmatch(r"[A-Za-z_][\w-]*(::[A-Za-z_][\w-]*)*", n))


def _generated_part(generated: tuple[config.Generated, ...]) -> str:
    recipes = "\n\n".join(
        f"# {g.name}: what `{g.command}` writes into a temp folder equals the committed {', '.join(g.outputs)}.\n"
        f"[group('gate')]\ngenerated-{g.name}:{_needs(g)}\n    uv run python -I -m blueprint.generated {g.name}"
        for g in generated
    )
    return (
        "# A recipe of the same name in the repo's justfile replaces these only through a declared override (gate.recipe-shadowing).\n"
        "# Generated files are current: each `[[tool.blueprint.gate.generated]]` entry is one step.\n\n" + recipes + "\n"
    )


def _python_root(repo: Path) -> Path:
    return repo / _python_folder(repo)


def _import_contracts(repo: Path, *, pyproject_text: str | None = None) -> bool:
    """Whether the repo declares import-linter contracts: `[tool.importlinter]` in the root pyproject.toml, or a `.importlinter` file."""
    if (_python_root(repo) / importlinter_tool.FILE).is_file():
        return True
    pyproject = gate_py.manifest(repo)
    if pyproject_text is None and not pyproject.is_file():
        return False
    tool = tomllib.loads(pyproject.read_text() if pyproject_text is None else pyproject_text).get("tool", {})
    return isinstance(tool, dict) and "importlinter" in tool


# The steps that read only the Python stack's own folder: with the stack in `backend/` their globs are scoped to it, so an edit in the
# frontend starts none of them. `lint-changed` and `test` are `*` by default and scope to the folder too: a repo whose Python steps read
# files outside it (a unit that reads `frontend/*`, a root document to spell-check) widens them in the repo's `.config/gate-inputs.toml`.
_PYTHON_STEPS = frozenset({"lint-changed", "typecheck", "deps", "arch", "test", "dep-audit"})


def _scoped(step: str, globs: list[str], py_folder: str) -> list[str]:
    """`globs` of a Python step with the stack in `py_folder`: each under that folder (`*` becomes `backend/*`)."""
    if py_folder == "." or step not in _PYTHON_STEPS:
        return globs
    return [f"{py_folder}/{g}" for g in globs]


def _step_inputs(
    steps: list[str],
    node_folder: str = ".",
    generated: tuple[config.Generated, ...] = (),
    py_folder: str = ".",
    node_keys: dict[str, str] | None = None,
    *,
    node_build: str = "",
) -> str:
    """The default input globs of the steps this gate runs that the blueprint knows, as the repo's `.config/gate-inputs.toml`."""
    table = tomllib.loads(_STEP_DEFAULTS.read_text())
    wide = table.pop("wide", {})
    for default, step in (node_keys or {}).items():  # a module's steps (`ui::lint`) read what the flat default (`ui-lint`) does
        table[step] = table.pop(default)
    for g in generated:
        table[f"generated-{g.name}"] = _generated_inputs(g)
    known = [s for s in dict.fromkeys(steps) if isinstance(table.get(s), list)]
    if not known:
        return ""
    lines = [
        "# The files each gate step reads (gate-runner):",
        "# a step none of whose inputs changed is not started.",
        "# The repo's .config/gate-inputs.toml holds only its exceptions: a list there widens a step, `[narrow]` with a reason narrows it.",
    ]
    glob = node_gate.inputs_folder(node_folder)
    build = f"{node_build}/*" if node_build else ""
    prefix = glob.removesuffix("*")  # `ui/`, or nothing for a folder at the repo root: a file name is then the root's own

    def expand(g: str) -> str:
        return prefix + g.removeprefix("@NODE@/") if g.startswith("@NODE@/") else build if g == "@BUILD@/*" else g

    expanded = {s: [expand(g) for g in table[s]] for s in known}
    scoped = {s: _scoped(s, [g for g in dict.fromkeys(expanded[s]) if g], py_folder) for s in known}
    for s in known:
        globs = scoped[s]
        lines.append(f"{_quote(s) if ':' in s else s} = [{', '.join(_quote(g) for g in (['*'] if '*' in globs else globs))}]")
    reasons = [s for s in known if s in wide and "*" in scoped[s]]
    if reasons:
        lines += ["", "[wide]", *(f"{s} = {_quote(wide[s])}" for s in reasons)]
    return "\n".join(lines) + "\n"


def _quote(text: str) -> str:
    """A TOML basic string for `text` (a glob or a reason: no control characters)."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _release_gate(repo: Path, settings: config.GateConfig) -> bool:
    """The release gate is rendered when the repo opts in, or when a recipe of its own needs `check-all` (`tag: check-all`):
    dropping it then left just refusing the whole justfile ("unknown dependency")."""
    return settings.release_gate or "check-all" in _referenced_recipes(own_recipe_text_with_modules(repo))


def _without_release_recipes(repo: Path, rendered: dict[str, str], steps: list[str]) -> dict[str, str]:
    """Drop release-only recipes, retaining any that the repo or another retained recipe references."""
    optional = {"check-all", "steps-all", "secrets-all", "scripts-all", "test-all", "deps-all", "typecheck-all", "size-all", "ui-test-all"}
    blocks = {path: text.split("\n\n") for path, text in rendered.items()}
    recipe = re.compile(r"(?m)^([\w-]+)(?:\s+[^\n:]*)?:")
    references = set(steps) | _referenced_recipes(own_recipe_text_with_modules(repo))
    for groups in blocks.values():
        references |= _referenced_recipes("\n".join(b for b in groups if not (m := recipe.search(b)) or m[1] not in optional))
    retained: set[str] = set()
    while found := (optional - retained - {"check-all"}) & references:
        retained |= found
        added = "\n".join(b for groups in blocks.values() for b in groups if (m := recipe.search(b)) and m[1] in found)
        references |= _referenced_recipes(added)
    kept = {
        path: "\n\n".join(b for b in groups if not (m := recipe.search(b)) or m[1] not in optional - retained)
        for path, groups in blocks.items()
    }
    # Dropping the last block drops the file's final newline with it (guards.just without size-all failed gate.just-fmt).
    return {path: text.rstrip("\n") + "\n" if rendered[path].endswith("\n") else text for path, text in kept.items()}


def _referenced_recipes(text: str) -> set[str]:
    headers = re.findall(r"(?m)^[\w-]+(?:[^\n:]*)?:([^\n]*)", text)
    calls = re.findall(r"(?:\bjust\s+|{{\s*just_executable\(\)\s*}}\s+)([^\n]*)", text)
    return set(re.findall(r"[\w-]+", " ".join([*headers, *calls])))


# `mod name` loads name.just, name/mod.just, name/justfile or name/.justfile; `mod name 'path'` names the file or folder.
_MOD = re.compile(r"(?m)^mod\??\s+([\w-]+)(?:\s+['\"]([^'\"]+)['\"])?")


def _mod_sources(base: Path, text: str) -> list[Path]:
    found: list[Path] = []
    for name, given in _MOD.findall(text):
        place = base / (given or name)
        found += [place] if given and not place.is_dir() else [base / f"{name}.just", *(place / f for f in ("mod.just", *JUSTFILES))]
    return found


def own_recipe_text(repo: Path) -> str:
    """The consumer's just sources, following nested imports but excluding rendered blueprint parts."""
    return _own_text(repo, lambda _base, _text: [])


def own_recipe_text_with_modules(repo: Path) -> str:
    """`own_recipe_text` plus the repo's `mod` modules: read only for recipe references, never for settings (a module's `set`
    lines are its own, never the root justfile's)."""
    return _own_text(repo, _mod_sources)


def _own_text(repo: Path, more: Callable[[Path, str], list[Path]]) -> str:
    return "\n".join(_own_sources(repo, more).values())


def own_recipe_files(repo: Path) -> dict[str, str]:
    """`own_recipe_text` by file: repo-relative path -> the file's text with its comment lines dropped."""
    return {path.relative_to(repo.resolve()).as_posix(): text for path, text in _own_sources(repo, lambda _base, _text: []).items()}


def _own_sources(repo: Path, more: Callable[[Path, str], list[Path]]) -> dict[Path, str]:
    pending = [repo / name for name in JUSTFILES]
    seen: dict[Path, str] = {}
    while pending:
        path = pending.pop().resolve()
        own_parts = any(path.is_relative_to((repo / f).resolve()) for f in (FOLDER, parts_folder.LEGACY))
        if path in seen or not path.is_relative_to(repo.resolve()) or not path.is_file() or own_parts:
            continue
        text = "\n".join(line for line in path.read_text().splitlines() if not line.lstrip().startswith("#"))
        seen[path] = text
        pending += [path.parent / name for name in re.findall(r"(?m)^import\??\s+['\"]([^'\"]+)['\"]", text)]
        pending += more(path.parent, text)
    return seen


def _justfile(repo: Path) -> Path:
    return next((repo / n for n in JUSTFILES if (repo / n).is_file()), repo / "justfile")


def justfile_name(repo: Path) -> str:
    """The repo-relative path of the repo's justfile (`justfile` when it has none yet)."""
    return _justfile(repo).relative_to(repo).as_posix()


def _imports(name: str) -> str:
    return f"import '{name}'"


def _root_parts(rendered: dict[str, str]) -> list[str]:
    """The rendered parts the root imports: those directly in the folder, not a module body (`modules/`, its module imports it)."""
    return [name for name in rendered if name.endswith(".just") and "/" not in name.removeprefix(f"{FOLDER}/")]


def preflight(repo: Path, *, pyproject_text: str | None = None) -> dict[str, str]:
    """Validate the enumerable render targets before render or init makes its first write."""
    with walk_cache():  # reads only, and asks the stack folder and the doc names dozens of times
        return _preflighted(repo, pyproject_text=pyproject_text)


def _preflighted(repo: Path, *, pyproject_text: str | None) -> dict[str, str]:
    if agents_block.on(repo):
        agents_docs.preflight(repo)
    rendered = parts(repo, pyproject_text=pyproject_text)
    rendered_header.require_parts(repo, rendered, _present(repo))
    for name, text in rendered.items():
        target = repo / name
        if not target.is_file() or target.read_text() != text:
            agents_docs.require_writable(repo, name)
    for stale in rendered_header.stale_parts(rendered, _present(repo)):
        agents_docs.require_removable(repo, stale)
    for folder in module_parts.own_folders(repo):
        name = node_gate.module_justfile(folder)
        if not (repo / name).exists():
            agents_docs.require_writable(repo, name)
    justfile = _justfile(repo)
    existing = justfile.read_text() if justfile.is_file() else ""
    moved = _legacy_imports(existing)
    root_parts = _root_parts(rendered)
    if moved != existing or not existing or _SETTING not in moved or any(_imports(name) not in moved for name in root_parts):
        agents_docs.require_writable(repo, justfile.relative_to(repo).as_posix())
    if agents_block.drift(repo) or values.drift(repo):
        agents_docs.require_writable(repo, agents_block.FILE)
    return rendered


def write(repo: Path, taken: frozenset[str] = frozenset()) -> list[str]:
    """Write every part, delete a stale one, and add the missing import lines to the repo's justfile (never touching the rest).

    `taken`: agent docs edited by hand that the owner approved overwriting.
    """
    rendered = preflight(repo)
    (repo / FOLDER).mkdir(parents=True, exist_ok=True)
    changed: list[str] = []
    for name, text in rendered.items():
        path = repo / name
        if not path.is_file() or path.read_text() != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            changed.append(name)
    for stale in rendered_header.stale_parts(rendered, _present(repo)):
        (repo / stale).unlink()
        changed.append(f"{stale} (removed)")
    # each module's own file: created once, then the repo's (it holds its custom recipes)
    changed.extend(
        node_gate.module_justfile(folder)
        for folder in module_parts.own_folders(repo)
        if module_parts.create_once(repo / node_gate.module_justfile(folder), f"{node_gate.module_import(folder)}\n")
        is module_parts.Made.CREATED
    )
    justfile = _justfile(repo)
    existing = justfile.read_text() if justfile.is_file() else ""
    moved = _legacy_imports(existing)
    if moved != existing:  # a repo on the old folder: its import lines follow the parts (`layout.blueprint-parts-in-config`)
        justfile.write_text(moved)
        existing = moved
        changed.append(justfile.name)
    updated = with_imports(existing, rendered)
    if updated != existing:
        justfile.write_text(updated)
        changed.append(justfile.name)
    return changed + agents_block.write(repo) + agents_docs.write(repo, taken) + values.write(repo)


def with_imports(existing: str, rendered: dict[str, str]) -> str:
    """The repo's justfile text with the setting and the import line of each rendered root part it lacks, added at the top."""
    lines = [] if existing else [_HEADER]
    if _SETTING not in existing:
        lines.append(_SETTING)
    lines += [_imports(name) for name in _root_parts(rendered) if _imports(name) not in existing]
    if not lines:
        return existing
    return "\n".join(lines).rstrip("\n") + "\n" + ("\n" + existing if existing else "")


def _legacy_imports(text: str) -> str:
    """`text` with each `import '.blueprint/...'` line pointing at the new folder."""
    return re.sub(rf"(?m)^(import\??\s+['\"]){re.escape(parts_folder.LEGACY)}/", rf"\g<1>{FOLDER}/", text)


def _present(repo: Path) -> list[str]:
    """The parts on disk, in the new folder and in the old one (the old ones are stale: `write` removes them, `drift` names them)."""
    return sorted(
        p.relative_to(repo).as_posix()
        for folder in (FOLDER, parts_folder.LEGACY)
        if (repo / folder).is_dir()
        for pattern in ("*.just", "modules/*.just", parts_folder.STEP_INPUTS)
        for p in (repo / folder).glob(pattern)
    )


def legacy_parts(repo: Path) -> list[str]:
    """The headerless parts `write` refuses until they are reconciled (deleted, then rendered)."""
    return rendered_header.legacy_parts(repo, parts(repo), _present(repo))


def drift(repo: Path) -> list[str]:
    """What differs between the committed parts and what is rendered now, one line each."""
    with walk_cache():  # reads only
        return _drift(repo)


def _drift(repo: Path) -> list[str]:
    if unavailable := agents_docs.template_diagnostics(repo):
        return unavailable
    rendered = parts(repo)
    found = rendered_header.part_drift(repo, rendered, _present(repo))
    if gate_py.adr_index(repo):
        found += [f"  {line}" for line in adr_index.problems(repo)]
    found += [f"  {line}" for line in (*agents_block.drift(repo), *agents_docs.drift(repo), *values.drift(repo))]
    justfile = _justfile(repo)
    text = justfile.read_text() if justfile.is_file() else ""
    found += [f"  {justfile.name}: does not {_imports(name)}" for name in _root_parts(rendered) if _imports(name) not in text]
    for folder in module_parts.own_folders(repo):
        own = repo / node_gate.module_justfile(folder)
        if not own.is_file():
            found.append(f"  {node_gate.module_justfile(folder)}: missing (`blueprint gate render` creates it)")
        elif node_gate.module_import(folder) not in own.read_text():
            found.append(f"  {node_gate.module_justfile(folder)}: does not `{node_gate.module_import(folder)}`")
    if _SETTING not in text:
        found.append(f"  {justfile.name}: does not `{_SETTING}` (a recipe of its own could not replace a base one)")
    return found


def check(repo: Path) -> int:
    """The exit code of `blueprint gate render --check`."""
    try:
        preflight(repo)
    except agents_docs.UnwritableError as exc:
        # A read-only checkout is judged, not changed: drift below is the answer (exit 1), not a refusal (exit 2).
        sys.stderr.write(f"render: read-only checkout, judging drift only ({exc})\n")
    except ModuleNotFoundError as exc:
        sys.stderr.write(f"render: {exc}\n")
        return 2
    found = drift(repo)
    if not found:
        sys.stdout.write(f"render: {repo.name}'s justfile parts are current\n")
        return 0
    sys.stderr.write(f"render: {len(found)} difference(s) from what the blueprint renders:\n")
    sys.stderr.write("".join(f"{line}\n" for line in found))
    unavailable = any("agent-doc templates unavailable:" in line for line in found)
    if not unavailable and not any("reconcile then render" in line or line.lstrip().startswith("cannot ") for line in found):
        sys.stderr.write("\nRun `uv run blueprint gate render` and commit the result.\n")
    return 2 if unavailable or any("cannot read AGENTS.md:" in line for line in found) else 1
