from __future__ import annotations

import posixpath
import tomllib
from dataclasses import replace
from pathlib import Path

from blueprint import gate_py, node_gate
from blueprint.gate_step import Scope, Step

_DEFAULTS = Path(__file__).resolve().parent / "step_inputs.toml"

_STANDARD = {
    step.name: step
    for step in (
        Step("blueprint", quick=1),
        Step("lint-changed", quick=2),
        Step("arch", quick=3, scope=Scope.FOLDER),
        Step("size", quick=4),
        Step("stdlib-shadow", quick=5),
        Step("scripts", quick=6),
        Step("typecheck", quick=7),
        Step("deps", scope=Scope.FOLDER),
        Step("test", scope=Scope.FOLDER),
        Step("dep-audit", scope=Scope.FOLDER),
    )
}


def standard(step: Step) -> Step:
    known = _STANDARD.get(step.name)
    return replace(step, quick=known.quick, scope=known.scope) if known else step


def quick(steps: list[Step]) -> list[str]:
    return [s.name for s in sorted(steps, key=lambda s: s.quick) if s.quick]


def _scoped(globs: list[str], step: Step | None, py_folder: str) -> list[str]:
    if step is not None and gate_py.root_step_name(step.name) != step.name and step.owner is not None:
        py_folder = step.owner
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
    named: dict[str, list[str]] | None = None,
) -> str:
    by_name = {s.name: s for s in steps}
    table = tomllib.loads(_DEFAULTS.read_text())
    wide = table.pop("wide", {})
    for default, step in (node_keys or {}).items():
        table[step] = table.pop(default)
    for step in steps:
        original = gate_py.root_step_name(step.name)
        if original != step.name and original in table:
            table[step.name] = table[original]
            if original in wide:
                wide[step.name] = wide[original]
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
    prefix = glob.removesuffix("*")

    def expand(g: str) -> str:
        return prefix + g.removeprefix("@NODE@/") if g.startswith("@NODE@/") else build if g == "@BUILD@/*" else g

    scoped = {s: _scoped([g for g in dict.fromkeys(expand(g) for g in table[s]) if g], by_name[s], py_folder) for s in known}
    for step, paths in (named or {}).items():
        if step in scoped:
            scoped[step] += paths
    scoped = {s: list(dict.fromkeys(posixpath.normpath(g) for g in globs)) for s, globs in scoped.items()}
    if settings_file:
        for s in known:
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
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
