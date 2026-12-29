from __future__ import annotations

import re

from blueprint import gate_graph
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing

_RUNS_TESTS = re.compile(r"\bpytest\b|\bcoverage\s+run\b")
_RENDERED = re.compile(r"blueprint\s+gate\s+test")


def _runs_suite(gate: gate_graph.Gate, name: str) -> bool:
    recipe = gate.recipes.get(name)
    return recipe is not None and _RUNS_TESTS.search(gate_graph.executable(recipe.body)) is not None


def _reachable_names(gate: gate_graph.Gate, start: str) -> list[str]:
    order = [start]
    for name in order:
        order += [n for n in sorted(gate.recipes.get(name, gate_graph.Recipe((), "")).names) if n in gate.recipes and n not in order]
    return sorted(set(order) - {start})


def _rendered(gate: gate_graph.Gate) -> str | None:
    named = next((n for n in ("test", "test-all") if n in gate.recipes and _RENDERED.search(gate.recipes[n].body)), None)
    return named if named in {*gate.stepped, *_reachable_names(gate, "check")} else None


def _suite_runners(gate: gate_graph.Gate) -> list[str]:
    return [n for n in ("check-extra", *_reachable_names(gate, "check-extra")) if _runs_suite(gate, n)]


def _evidence(rendered: str, extra: list[str]) -> str:
    return f"`{', '.join(extra)}` runs the test suite under check-extra, and `{rendered}` already does: every `just check` runs it twice"


def one_test_run(ctx: Context) -> Finding:
    gate = gate_graph.load(ctx)
    if gate is None or not gate.recipes:
        return not_applicable("no justfile the runner could read")
    rendered = _rendered(gate)
    if rendered is None:
        return not_applicable("the gate runs no rendered `test` step, so there is no second run to find")
    extra = _suite_runners(gate)
    if not extra:
        return passing(f"`{rendered}` is the one place the suite runs")
    return failing(
        _evidence(rendered, extra),
        "delete the extra run; keep the floor in `[tool.blueprint.test] floor` (the rendered step passes it), or `blueprint gate test` "
        "for a unit that needs its own arguments",
        FixedBy.OWNER,
    )
