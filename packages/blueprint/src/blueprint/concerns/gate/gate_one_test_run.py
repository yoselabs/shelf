"""`gate.one-test-run`: the suite runs in one place, the rendered `test` step; a second pytest under `check-extra` runs it twice.

A repo that adds `pytest --cov --cov-fail-under=N` to `check-extra` beside the rendered `test` step pays the suite's minutes twice per
`just check`, and keeps its floor in a third place. The floor belongs in `[tool.blueprint.test] floor`, which the rendered step passes.
"""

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
    """The recipes `start` reaches through dependencies and calls, `start` itself left out, in name order."""
    order = [start]
    for name in order:  # the list grows while it is read: each recipe adds the ones it names
        order += [n for n in sorted(gate.recipes.get(name, gate_graph.Recipe((), "")).names) if n in gate.recipes and n not in order]
    return sorted(set(order) - {start})


def _rendered(gate: gate_graph.Gate) -> str | None:
    """The rendered `test` recipe `check` runs (`test` or `test-all`), or None."""
    named = next((n for n in ("test", "test-all") if n in gate.recipes and _RENDERED.search(gate.recipes[n].body)), None)
    return named if named in {*gate.stepped, *_reachable_names(gate, "check")} else None


def _suite_runners(gate: gate_graph.Gate) -> list[str]:
    """The recipes `check-extra` is, or reaches, that run the suite."""
    return [n for n in ("check-extra", *_reachable_names(gate, "check-extra")) if _runs_suite(gate, n)]


def _evidence(rendered: str, extra: list[str]) -> str:
    return f"`{', '.join(extra)}` runs the test suite under check-extra, and `{rendered}` already does: every `just check` runs it twice"


def one_test_run(ctx: Context) -> Finding:
    """Fail when a recipe `check-extra` reaches runs pytest while a rendered `test` recipe, which `check` runs, already does."""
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
