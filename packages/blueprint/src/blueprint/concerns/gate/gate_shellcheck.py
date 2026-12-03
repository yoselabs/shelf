"""Gate shellcheck: bash recipe bodies are shellchecked; the `scripts` step reads `*.sh` files only (shelf-zc4m.9)."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from blueprint import gate_graph
from blueprint.concerns.gate import gate_unreadable
from blueprint.model import Context, Finding, failing, not_applicable, not_checked, passing

# What just interpolates at run time (`{{ scope }}`, `{{invocation_directory()}}`) is one safe word to shellcheck.
_INTERPOLATION = re.compile(r"\{\{[^}]*\}\}")
_PLACEHOLDER = "placeholder"
_SHEBANG_SHELL = re.compile(r"^#!.*\b(?:ba|da|k)?sh\b")
_SHELLS = frozenset({"bash", "sh", "dash", "ksh"})
# `[ "{{ scope }}" = all ]` becomes `[ "placeholder" = all ]`: a constant to shellcheck (SC2050), the placeholder's doing, not the body's;
# `for w in {{ names }}` becomes `for w in placeholder`, a loop that runs once (SC2043), a variadic parameter's list read as one word.
_IGNORED = "SC2050,SC2043"
# shellcheck -f gcc: `<file>:<line>:<col>: <severity>: <message> [SC2086]`
_FINDING = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\d+: \w+: .*\[(?P<code>SC\d+)\]$")


def _shell_body(recipe: gate_graph.Recipe) -> str | None:
    """The recipe's body as a shell script with every interpolation replaced, or None when it is not a shell body."""
    script = recipe.script
    first = recipe.body.lstrip().split("\n", 1)[0]
    if recipe.is_shebang:
        if not _SHEBANG_SHELL.match(first):
            return None
        text = recipe.body
    elif script is False:
        return None
    else:
        command = script.get("command") if isinstance(script, dict) else "bash"  # a bare `[script]` runs the declared bash
        if command not in _SHELLS:
            return None
        text = f"#!/usr/bin/env {command}\n{recipe.body}"
    return _INTERPOLATION.sub(_PLACEHOLDER, text)


def _findings(ctx: Context, bodies: dict[str, str]) -> list[str] | None:
    """`recipe:line SCxxxx` of each shellcheck finding in the bodies; None when shellcheck did not run."""
    with tempfile.TemporaryDirectory(prefix="blueprint-recipes-") as tmp:
        files = {}
        for index, (name, body) in enumerate(bodies.items()):
            path = Path(tmp) / f"{index}.sh"
            path.write_text(body + "\n", encoding="utf-8")
            files[str(path)] = name
        rc = ctx.path(".shellcheckrc")
        done = ctx.run_fresh("shellcheck", "-f", "gcc", "-e", _IGNORED, *(["--rcfile", str(rc)] if rc.is_file() else []), *files)
    if done is None:
        return None
    matches = (_FINDING.match(line) for line in done.stdout.splitlines())
    return [f"{files[m['file']]}:{m['line']} {m['code']}" for m in matches if m and m["file"] in files]


def shellcheck(ctx: Context) -> Finding:
    """A shebang-bash or `[script]` recipe body has a shellcheck finding."""
    if (blind := gate_unreadable.unreadable(ctx, "its recipe bodies")) is not None:
        return blind
    gate = gate_graph.load(ctx)
    if gate is None or not gate.recipes:
        return not_applicable("no gate recipes to read")
    bodies = {name: body for name, recipe in sorted(gate.recipes.items()) if (body := _shell_body(recipe)) is not None}
    if not bodies:
        return passing("no shell recipe body to check")
    problems = _findings(ctx, bodies) if ctx.has("shellcheck") else None
    if problems is None:
        return not_checked(
            "shellcheck is absent or did not finish: the recipe bodies were not linted", "run `just tools` (shellcheck is pinned in mise)"
        )
    if problems:
        return failing(
            f"shellcheck finds in recipe bodies: {', '.join(problems)}",
            "fix the body (quote the variable, ...) or disable the one code on the line with `# shellcheck disable=SCxxxx` and say why",
        )
    return passing(f"{len(bodies)} recipe bodies pass shellcheck")
