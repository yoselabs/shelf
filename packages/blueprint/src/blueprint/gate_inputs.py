"""What the standard gate steps are beyond their recipe (preflight, the folder they read) and the input globs each step starts on."""

from __future__ import annotations

import posixpath
import tomllib
from dataclasses import replace
from pathlib import Path

from blueprint import node_gate
from blueprint.gate_step import Scope, Step

_DEFAULTS = Path(__file__).resolve().parent / "step_inputs.toml"

# By name, so a repo's own `steps` entry with a standard name counts as that step. `quick` is its place in `just preflight` (a few
# seconds each); a `FOLDER` step reads only its stack's folder, so with the stack in `backend/` an edit elsewhere starts none of them.
# A repo whose steps read files outside the folder (a unit that reads `frontend/*`) widens them in its `.config/gate-inputs.toml`.
_STANDARD = {
    step.name: step
    for step in (
        Step("blueprint", quick=1),
        Step("lint-changed", quick=2, scope=Scope.FOLDER),
        Step("arch", quick=3, scope=Scope.FOLDER),
        Step("size", quick=4),
        Step("stdlib-shadow", quick=5),
        Step("scripts", quick=6),
        Step("typecheck", scope=Scope.FOLDER),
        Step("deps", scope=Scope.FOLDER),
        Step("test", scope=Scope.FOLDER),
        Step("dep-audit", scope=Scope.FOLDER),
    )
}


def standard(step: Step) -> Step:
    """`step` with the preflight place and the scope its name stands for."""
    known = _STANDARD.get(step.name)
    return replace(step, quick=known.quick, scope=known.scope) if known else step


def quick(steps: list[Step]) -> list[str]:
    """The names of the quick steps of this gate, in preflight order."""
    return [s.name for s in sorted(steps, key=lambda s: s.quick) if s.quick]


def _scoped(globs: list[str], step: Step | None, py_folder: str) -> list[str]:
    """`globs` of a step, each under `py_folder` when the step reads only that folder (`*` becomes `backend/*`)."""
    if py_folder == "." or step is None or step.scope is not Scope.FOLDER:
        return globs
    return [f"{py_folder}/{g}" for g in globs]


def table(
    steps: list[Step],
    node_folder: str = ".",
    py_folder: str = ".",
    node_keys: dict[str, str] | None = None,
    *,
    node_build: str = "",
    settings_file: str = "",
    outside: list[str] | None = None,
) -> str:
    """The default input globs of the steps this gate runs that the blueprint knows, as the repo's `.config/gate-inputs.toml`.

    `outside`: the lint step's globs for the paths it reads outside `py_folder` (`gate_py.outside_globs`).
    `settings_file`: the state file holding the engine's settings, an input of the steps that read them ("" when it holds none).
    """
    by_name = {s.name: s for s in steps}
    table = tomllib.loads(_DEFAULTS.read_text())
    wide = table.pop("wide", {})
    for default, step in (node_keys or {}).items():  # a module's steps (`ui::lint`) read what the flat default (`ui-lint`) does
        table[step] = table.pop(default)
    table.update({s.name: list(s.reads) for s in steps if s.reads is not None})
    known = [s for s in by_name if isinstance(table.get(s), list)]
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

    scoped = {s: _scoped([g for g in dict.fromkeys(expand(g) for g in table[s]) if g], by_name[s], py_folder) for s in known}
    if "lint-changed" in scoped:
        scoped["lint-changed"] += outside or []
    # gate-runner matches git's paths, which hold no `./` or `..`
    scoped = {s: list(dict.fromkeys(posixpath.normpath(g) for g in globs)) for s, globs in scoped.items()}
    if settings_file:
        for s in known:
            # Declared steps, and the folder's steps that read everything in it (lint and test, whose settings the file holds).
            declared = by_name[s].reads is not None
            narrowed = by_name[s].scope is Scope.FOLDER and "*" in table[s]
            if "*" not in scoped[s] and (declared or narrowed):
                scoped[s] = [*scoped[s], settings_file]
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
