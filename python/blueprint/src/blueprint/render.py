from __future__ import annotations

import re
import shlex
import sys
import tomllib
from pathlib import Path

from blueprint import (
    adr_index,
    agents_block,
    agents_docs,
    code_files,
    config,
    dev_session,
    floor,
    gate_graph,
    gate_inputs,
    gate_js,
    gate_member,
    gate_py,
    guards_gate,
    images_gate,
    module_parts,
    node_gate,
    own_recipes,
    parts_folder,
    python_gate,
    rendered_header,
    step_parts,
    values,
    workflows_gate,
    workspace_init,
)
from blueprint.errors import BlueprintError
from blueprint.gate_graph import JUSTFILES
from blueprint.gate_step import Part, Step
from blueprint.model import walk_cache
from blueprint.profile import detect_stacks, load_state, python_stack_folder
from blueprint.tools import importlinter as importlinter_tool

FOLDER = parts_folder.FOLDER
_TEMPLATES = Path(__file__).resolve().parent / "just"
INPUTS_PART = f"{FOLDER}/step-inputs.toml"
_SETTING = "set allow-duplicate-recipes"
_HEADER = (
    "# The gate runner is just (ADR 0023), pinned as the `rust-just` dev dependency: `uv run just check`.\n"
    'set shell := ["bash", "-euo", "pipefail", "-c"]\n'
)

_STACKS = {
    "python-uv": ("python", ("lint-changed", "typecheck", "deps", "test", "stdlib-shadow", "dep-audit")),
    "python": ("python", ("lint-changed", "typecheck", "deps", "test", "stdlib-shadow")),
    "shell": ("shell", ("scripts",)),
    "js": ("js", ("js-lint",)),
}
_WHOLE = {
    "size": "size-all",
    "secrets": "secrets-all",
    "test": "test-all",
    "scripts": "scripts-all",
    "js-lint": "js-lint-all",
    "lint-changed": "lint",
    "deps": "deps-all",
    "typecheck": "typecheck-all",
}
_COMMON_STEPS = ("blueprint", "secrets")


def _stack_parts(repo: Path, shell: list[str] | None, javascript: list[str] | None) -> list[tuple[str, tuple[str, ...]]]:
    found = [_STACKS[s] for s in detect_stacks(repo, load_state(repo).skip) if s in _STACKS and s != "shell"]
    if shell or workspace_init.wanted(repo, _python_folder(repo)):
        found.append(_STACKS["shell"])
    if gate_js.loose_from(repo, javascript):
        found.append(_STACKS["js"])
    seen: dict[str, tuple[str, ...]] = {}
    for name, steps in found:
        seen.setdefault(name, steps)
    return sorted(seen.items())


def _unsuffixed_shell(repo: Path, shell: list[str] | None) -> list[str]:
    ends = (".sh", ".bash", ".bats", ".ksh")
    found = {f for f in shell or () if not f.endswith(ends)}
    if workspace_init.wanted(repo, _python_folder(repo)):
        found.add(workspace_init.PATH)
    return sorted(found)


def _tasks_recipes(repo: Path) -> str:
    return "\n" + (_TEMPLATES / "tasks.just").read_text() if (repo / ".beads").is_dir() else ""


def _python_folder(repo: Path) -> str:
    folders = python_gate.folders(repo, load_state(repo).skip)
    return folders[0] if len(folders) > 1 else python_stack_folder(repo)


_UV_RUN = re.compile(r"\buv run (?!--project)")


def _in_python_folder(rendered: dict[str, str], folder: str) -> dict[str, str]:
    marker = "[working-directory('@PY@')]\n"
    out: dict[str, str] = {}
    for name, text in rendered.items():
        if folder == ".":
            out[name] = text.replace(marker, "")
        else:
            out[name] = text.replace("@PY@", folder) if marker in text else _UV_RUN.sub(f"uv run --project {shlex.quote(folder)} ", text)
    return out


def _project_name(folder: str) -> str:
    return "root" if folder == "." else folder


def _label_flags(steps: list[str], whole: list[str], owners: dict[str, str]) -> str:
    if len(set(owners.values())) < 2:
        return ""
    whole_of = {w: s for s, w in zip(steps, whole, strict=False)}
    out = []
    for name in dict.fromkeys([*steps, *whole]):
        folder = owners.get(whole_of.get(name, name))
        out.append(f"--label {name}={_project_name(folder) if folder else 'repo'}:{name} ")
    return "--invoked-from {{ invocation_directory() }} " + "".join(out)


def _test_flags(steps: list[str]) -> str:
    tests: list[str] = []
    checks: list[str] = []
    for step in steps:
        name = step.rsplit("::", 1)[-1].removesuffix("-all")
        name = gate_py.root_step_name(name)
        if name in {"test", "ui-test"}:
            tests.append(step)
        elif name in {"lint", "lint-changed", "typecheck", "types"} or name.endswith(("-lint", "-types", "-typecheck")):
            checks.append(step)
    return "".join(f"--test-step {name} " for name in tests) + "".join(f"--static-step {name} " for name in checks)


def parts(repo: Path, *, pyproject_text: str | None = None) -> dict[str, str]:
    with walk_cache():
        return _parts(repo, pyproject_text=pyproject_text)


def _template_step(name: str, owner: str | None = None, *, whole: str | None = None) -> Step:
    release = _WHOLE.get(name) or whole
    return Step(name, owner=owner, whole=Step(release) if release else None)


def _compose(
    repo: Path,
    settings: config.GateConfig,
    pyproject_text: str | None,
    *,
    node: node_gate.NodePlan | None,
    arch: bool,
    py_folder: str,
    stacks: list[tuple[str, tuple[str, ...]]],
) -> tuple[list[Step], list[Part]]:
    fixed = [
        images_gate.part(repo, settings=settings),
        workflows_gate.part(repo),
        guards_gate.part(repo, pyproject_text=pyproject_text),
    ]
    generated = gate_py.generated_steps(gate_py.generated(repo, settings=settings))
    declared = gate_py.declared(repo, settings=settings)
    held = [
        *(p for p in fixed if p),
        *step_parts.generated(generated),
        *step_parts.declared(declared),
    ]
    node_steps = [_template_step(s, node.folder, whole=node.whole.get(s)) for s in node.steps] if node else []
    composed = [
        *(_template_step(s) for s in _COMMON_STEPS),
        *(
            _template_step(step, py_folder if name == "python" else None)
            for name, group in stacks
            for step in (*group, *(("arch",) if name == "python" and arch else ()))
        ),
        *node_steps,
        *(s for p in fixed if p for s in p.steps),
        *generated,
        *declared,
        *(_template_step(s) for s in settings.steps),
    ]
    first: dict[str, Step] = {}
    for step in composed:
        first.setdefault(step.name, step)
    expanded = python_gate.steps(repo, list(first.values()), load_state(repo).skip)
    return [python_gate.standard(s) for s in expanded], held


def _parts(repo: Path, *, pyproject_text: str | None) -> dict[str, str]:
    pyproject = None if pyproject_text is None else tomllib.loads(pyproject_text)
    settings = config.tool(repo, pyproject=pyproject)[0].gate
    node = node_gate.plan(repo)
    arch = _import_contracts(repo, pyproject_text=pyproject_text)
    py_folder = _python_folder(repo)
    files = code_files.code_files(repo)
    shell = code_files.listed_from(repo, code_files.SHELL, files)
    javascript = code_files.listed_from(repo, code_files.NODE, files)
    stacks = _stack_parts(repo, shell, javascript)
    ordered, held = _compose(repo, settings, pyproject_text, node=node, arch=arch, py_folder=py_folder, stacks=stacks)
    steps = [s.name for s in ordered]
    quick = _preflight_steps(ordered, settings)
    release = _release_gate(repo, settings)
    whole: list[str] = [s.whole.name if s.whole else s.name for s in ordered] if release else []
    owners = {s.name: s.owner for s in ordered if s.owner is not None}
    base = (_TEMPLATES / "base.just").read_text()
    base = base.replace("@STEPS@", " ".join(f'"{s}"' for s in steps)).replace("@STEPS_ALL@", " ".join(f'"{s}"' for s in whole))
    base = base.replace("@PREFLIGHT_NAMES@", ", ".join(quick)).replace("@PREFLIGHT@", " ".join(f'"{s}"' for s in quick))
    labels = _label_flags(steps, whole, owners)
    if not labels and gate_member.workspace(repo / py_folder):
        labels = "--invoked-from {{ invocation_directory() }} "
    base = base.replace("@LABELS@", labels)
    base = base.replace("@TEST_ORDER@", _test_flags(steps))
    own = gate_graph.MINIMUM_VERSION.search(own_recipes.own_recipe_text(repo))
    base = base.replace("@MINIMUM@", "" if own else f"set minimum-version := '{gate_graph.MINIMUM_JUST}'\n\n")
    own_script = gate_graph.SCRIPT_INTERPRETER_DECLARED.search(own_recipes.own_recipe_text(repo))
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
    rendered.update({**module_parts.standalone(repo), **dev_session.parts(repo)})
    rendered.update({f"{FOLDER}/{p.file}": p.text(capper=gate_py.CAPPER) for p in held})
    state = config.engine_file(repo)
    if inputs := gate_inputs.table(
        ordered,
        node.folder if node else ".",
        py_folder,
        node.inputs_keys if node and node.module else None,
        node_build=node.build if node else "",
        settings_file=config.STATE_FILE if state else "",
        named={"scripts": _unsuffixed_shell(repo, shell)},
    ):
        rendered[INPUTS_PART] = inputs
    for name, _ in stacks:
        text = (_TEMPLATES / f"{name}.just").read_text()
        text = gate_py.python_template(text, repo / py_folder)
        rendered[f"{FOLDER}/{name}.just"] = text + (
            "\n" + (_TEMPLATES / "python_arch.just").read_text() if name == "python" and arch else ""
        )
    rendered.update(floor.rendered_for(dict(stacks), javascript_code=bool(javascript)))
    if not release:
        rendered = _without_release_recipes(repo, rendered, steps)
    rendered = _in_python_folder(rendered, py_folder)
    for index, folder in enumerate(python_gate.folders(repo, load_state(repo).skip)[1:], 2):
        rendered[python_gate.part_path(index)] = python_gate.template(repo, folder, index, _TEMPLATES)
    if workspace_init.wanted(repo, py_folder):
        rendered[workspace_init.PATH] = workspace_init.render(py_folder, node_gate.install_folders(repo))
    if settings.adr_index and adr_index.files(repo):
        rendered[adr_index.INDEX_PATH] = adr_index.index(repo)
    return rendered_header.just_parts(rendered)


def _preflight_steps(ordered: list[Step], settings: config.GateConfig) -> list[str]:
    steps = [s.name for s in ordered]
    if unknown := [name for name in settings.preflight if name not in steps]:
        message = f"`preflight` of the gate settings names steps the gate does not run: {', '.join(unknown)}; its steps: {', '.join(steps)}"
        raise BlueprintError(message)
    return list(dict.fromkeys([*gate_inputs.quick(ordered), *settings.preflight]))


def _python_root(repo: Path) -> Path:
    return repo / _python_folder(repo)


def _import_contracts(repo: Path, *, pyproject_text: str | None = None) -> bool:
    if (_python_root(repo) / importlinter_tool.FILE).is_file():
        return True
    pyproject = gate_py.manifest(_python_root(repo)) if len(python_gate.folders(repo)) > 1 else gate_py.manifest(repo)
    if pyproject_text is None and not pyproject.is_file():
        return False
    tool = tomllib.loads(pyproject.read_text() if pyproject_text is None else pyproject_text).get("tool", {})
    return isinstance(tool, dict) and "importlinter" in tool


def _release_gate(repo: Path, settings: config.GateConfig) -> bool:
    return settings.release_gate or "check-all" in _referenced_recipes(own_recipes.own_recipe_text_with_modules(repo))


def _without_release_recipes(repo: Path, rendered: dict[str, str], steps: list[str]) -> dict[str, str]:
    optional = {
        "check-all",
        "steps-all",
        "secrets-all",
        "scripts-all",
        "js-lint-all",
        "test-all",
        "deps-all",
        "typecheck-all",
        "size-all",
        "ui-test-all",
    }
    blocks = {path: text.split("\n\n") for path, text in rendered.items()}
    recipe = re.compile(r"(?m)^([\w-]+)(?:\s+[^\n:]*)?:")
    references = set(steps) | _referenced_recipes(own_recipes.own_recipe_text_with_modules(repo))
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
    return {path: text.rstrip("\n") + "\n" if rendered[path].endswith("\n") else text for path, text in kept.items()}


def _referenced_recipes(text: str) -> set[str]:
    headers = re.findall(r"(?m)^[\w-]+(?:[^\n:]*)?:([^\n]*)", text)
    calls = re.findall(r"(?:\bjust\s+|{{\s*just_executable\(\)\s*}}\s+)([^\n]*)", text)
    return set(re.findall(r"[\w-]+", " ".join([*headers, *calls])))


def _justfile(repo: Path) -> Path:
    return next((repo / n for n in JUSTFILES if (repo / n).is_file()), repo / "justfile")


def justfile_name(repo: Path) -> str:
    return _justfile(repo).relative_to(repo).as_posix()


def _imports(name: str) -> str:
    return f"import '{name}'"


def _root_parts(rendered: dict[str, str]) -> list[str]:
    return [name for name in rendered if name.endswith(".just") and "/" not in name.removeprefix(f"{FOLDER}/")]


def preflight(repo: Path, *, pyproject_text: str | None = None) -> dict[str, str]:
    with walk_cache():
        rendered = _expected(repo, pyproject_text=pyproject_text)
        _preflighted(repo, rendered)
        return rendered


def _expected(repo: Path, *, pyproject_text: str | None = None) -> dict[str, str]:
    if agents_block.on(repo):
        agents_docs.preflight(repo)
    return parts(repo, pyproject_text=pyproject_text)


def _preflighted(repo: Path, rendered: dict[str, str]) -> None:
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


def write(repo: Path, taken: frozenset[str] = frozenset()) -> list[str]:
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
    changed.extend(
        node_gate.module_justfile(folder)
        for folder in module_parts.own_folders(repo)
        if module_parts.create_once(repo / node_gate.module_justfile(folder), f"{node_gate.module_import(folder)}\n")
        is module_parts.Made.CREATED
    )
    justfile = _justfile(repo)
    existing = justfile.read_text() if justfile.is_file() else ""
    moved = _legacy_imports(existing)
    if moved != existing:
        justfile.write_text(moved)
        existing = moved
        changed.append(justfile.name)
    updated = with_imports(existing, rendered)
    if updated != existing:
        justfile.write_text(updated)
        changed.append(justfile.name)
    return changed + agents_block.write(repo) + agents_docs.write(repo, taken) + values.write(repo)


def with_imports(existing: str, rendered: dict[str, str]) -> str:
    lines = [] if existing else [_HEADER]
    if _SETTING not in existing:
        lines.append(_SETTING)
    lines += [_imports(name) for name in _root_parts(rendered) if _imports(name) not in existing]
    if not lines:
        return existing
    return "\n".join(lines).rstrip("\n") + "\n" + ("\n" + existing if existing else "")


def _legacy_imports(text: str) -> str:
    return re.sub(rf"(?m)^(import\??\s+['\"]){re.escape(parts_folder.LEGACY)}/", rf"\g<1>{FOLDER}/", text)


def _present(repo: Path) -> list[str]:
    return sorted(
        p.relative_to(repo).as_posix()
        for folder in (FOLDER, parts_folder.LEGACY)
        if (repo / folder).is_dir()
        for pattern in ("*.just", "modules/*.just", "*.base.toml", parts_folder.STEP_INPUTS)
        for p in (repo / folder).glob(pattern)
    )


def legacy_parts(repo: Path) -> list[str]:
    return rendered_header.legacy_parts(repo, parts(repo), _present(repo))


def drift(repo: Path) -> list[str]:
    with walk_cache():
        return _drift(repo, None)


def _drift(repo: Path, rendered: dict[str, str] | None) -> list[str]:
    if unavailable := agents_docs.template_diagnostics(repo):
        return unavailable
    if rendered is None:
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
    with walk_cache():
        return _check(repo)


def _check(repo: Path) -> int:
    rendered = None
    try:
        rendered = _expected(repo)
        _preflighted(repo, rendered)
    except agents_docs.UnwritableError as exc:
        sys.stderr.write(f"render: read-only checkout, judging drift only ({exc})\n")
    except ModuleNotFoundError as exc:
        sys.stderr.write(f"render: {exc}\n")
        return 2
    found = _drift(repo, rendered)
    if not found:
        sys.stdout.write(f"render: {repo.name}'s justfile parts are current\n")
        return 0
    sys.stderr.write(f"render: {len(found)} difference(s) from what the blueprint renders:\n")
    sys.stderr.write("".join(f"{line}\n" for line in found))
    unavailable = any("agent-doc templates unavailable:" in line for line in found)
    if not unavailable and not any("reconcile then render" in line or line.lstrip().startswith("cannot ") for line in found):
        sys.stderr.write("\nRun `uv run blueprint gate render` and commit the result.\n")
    return 2 if unavailable or any("cannot read AGENTS.md:" in line for line in found) else 1
