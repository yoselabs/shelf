from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.testing import Repo

_NOT_PASSING = {Verdict.FAILING, Verdict.NOT_SET_UP}
_FILES = {
    "package.json": (
        '{"engines": {"node": ">=24"}, "packageManager": "pnpm@10.0.0", "devDependencies": {"vitest": "3.0.0", "knip": "5.0.0"}}'
    ),
    "pnpm-lock.yaml": "lockfileVersion: 9\n",
    "biome.json": '{"extends": [".config/blueprint/biome.base.json"]}',
    "tsconfig.json": '{"extends": "./.config/blueprint/tsconfig.base.json"}',
    "knip.json": "{}",
    "vitest.config.ts": "export default { test: { coverage: { thresholds: { lines: 90 } } } }",
    ".dependency-cruiser.cjs": (
        'module.exports = { forbidden: [{ name: "no-circular", severity: "error", from: {}, to: { circular: true } }] }'
    ),
    "typos.toml": "[default]\n",
    "docs/agents/node.md": "node\n",
    "AGENTS.md": "docs/agents/node.md\n",
    ".pre-commit-config.yaml": "biome typos\n",
}
_STEPS = (
    "pnpm install --frozen-lockfile",
    "biome ci .",
    "tsc --noEmit",
    "knip",
    "vitest run --coverage",
    "depcruise src --config .dependency-cruiser.cjs",
    "python -I -m blueprint.node_audit",
    "typos",
)


def _gate(*steps: str) -> str:
    return "check:\n" + "".join(f"\t{s}\n" for s in steps)


def _green(repo: Repo) -> None:
    for rel, text in _FILES.items():
        repo.write(rel, text)
    repo.write("justfile", _gate(*_STEPS))


def _rows(repo: Repo) -> dict[str, Verdict]:
    return {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows if r.id.startswith("stack.node.")}


def _without_step(step: str) -> Callable[[Repo], object]:
    return lambda repo: repo.write("justfile", _gate(*(s for s in _STEPS if s != step)))


def _plant_in(path: str, old: str, new: str) -> Callable[[Repo], object]:
    return lambda repo: repo.write(path, _FILES[path].replace(old, new))


_PLANTED = {
    "formatter": _without_step("biome ci ."),
    "linter": _plant_in("biome.json", "biome.base.json", "mine.json"),
    "types": _plant_in("tsconfig.json", "tsconfig.base.json", "mine.json"),
    "types-in-the-gate": _without_step("tsc --noEmit"),
    "dependencies": _without_step("knip"),
    "tests": _without_step("vitest run --coverage"),
    "coverage": _plant_in("vitest.config.ts", "thresholds", "limits"),
    "architecture": _without_step("depcruise src --config .dependency-cruiser.cjs"),
}


@pytest.mark.parametrize("planted", sorted(_PLANTED))
def test_each_planted_defect_turns_its_node_row_red(repo: Repo, planted: str) -> None:
    _green(repo)
    if planted == "dependencies":
        repo.declare_module(".")
        repo.write("justfile", "check: ui-deps\n\nui-deps:\n    knip\n")
        assert _rows(repo)["stack.node.obligation.unused-code"] == Verdict.PASSING
    _PLANTED[planted](repo)
    if planted == "dependencies":
        rows = run(repo.root, concern="stack", env=repo.env).rows
        assert [(row.project, row.verdict) for row in rows if row.id == "stack.node.obligation.unused-code"] == [(".", Verdict.FAILING)]
        return
    role = planted.removesuffix("-in-the-gate")
    assert _rows(repo)[f"stack.node.{role}"] in _NOT_PASSING
