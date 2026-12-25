from __future__ import annotations

import re

from blueprint import gate_graph
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing

_ADMITS_SPACE = re.compile(r"\.|\[\^|\\[sSWDPp]| |\(\?")


def _one_word(parameter: gate_graph.Parameter) -> bool:
    return parameter.pattern is not None and _ADMITS_SPACE.search(parameter.pattern.replace("\\.", "")) is None


class _Scan:
    def __init__(self) -> None:
        self.quote = ""
        self.comment = False
        self.escaped = False
        self.previous = "\n"

    def line(self) -> None:
        self.comment = False
        self.previous = "\n"

    def text(self, text: str) -> None:
        for char in text:
            if self.comment:
                break
            if self.escaped:
                self.escaped = False
            elif char == "\\" and self.quote != "'":
                self.escaped = True
            elif self.quote:
                self.quote = "" if char == self.quote else self.quote
            elif char in "'\"":
                self.quote = char
            elif char == "#" and self.previous.isspace():
                self.comment = True
            self.previous = char

    def bare(self) -> bool:
        return not self.quote and not self.comment


def unquoted(recipe: gate_graph.Recipe) -> list[str]:
    if not recipe.shell:
        return []
    by_name = {p.name: p for p in recipe.parameters}
    found: list[str] = []
    scan = _Scan()
    for line in recipe.lines:
        scan.line()
        if recipe.linewise:
            scan.quote = ""
        for kind, text in line:
            if kind != "param":
                scan.text(text)
                continue
            parameter = by_name[text]
            if scan.bare() and parameter.kind == "singular" and not _one_word(parameter) and text not in found:
                found.append(text)
            scan.previous = "x"
    return found


def just_quoting(ctx: Context) -> Finding:
    gate = gate_graph.load(ctx)
    if gate is None:
        return not_applicable("no gate: gate.one-command reports the missing one")
    if not gate.recipes:
        return not_applicable("just could not read the recipes")
    hits = {name: params for name, recipe in sorted(gate.recipes.items()) if (params := unquoted(recipe))}
    if not hits:
        return passing(f"every parameter of the {len(gate.recipes)} recipes is quoted in its body")
    listed = "; ".join(f"{name}: {', '.join('{{ ' + p + ' }}' for p in params)}" for name, params in hits.items())
    return failing(
        f"a parameter outside quotes splits on spaces and expands globs: {listed}",
        "write `'{{ param }}'` or `{{ quote(param) }}`, or constrain it with `[arg('param', pattern='[A-Za-z0-9_.-]+')]`"
        " (a variadic `+names` is a list and stays bare)",
        FixedBy.AGENT,
    )
