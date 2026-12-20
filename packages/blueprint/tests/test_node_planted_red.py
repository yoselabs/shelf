"""D5: the node profile is run red and green in a scratch repo; the rule that earns `evidenced` is worded once, everywhere."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.stacks import stack
from blueprint.concerns.stacks.profile_data import PROFILE_DIR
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
    "biome.json": '{"linter": {"enabled": true}}',
    "tsconfig.json": '{"compilerOptions": {"strict": true}}',
    "knip.json": "{}",
    "vitest.config.ts": "export default { test: { coverage: { thresholds: { lines: 90 } } } }",
    ".dependency-cruiser.cjs": "module.exports = { forbidden: [] }",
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


# role -> the defect planted (a lint error and a type error among them) and the one row that must go red
_PLANTED = {
    "formatter": _without_step("biome ci ."),
    "linter": _plant_in("biome.json", '"linter"', '"lint"'),
    "types": _plant_in("tsconfig.json", '"strict"', '"loose"'),
    "types-in-the-gate": _without_step("tsc --noEmit"),
    "dependencies": _without_step("knip"),
    "tests": _without_step("vitest run --coverage"),
    "coverage": _plant_in("vitest.config.ts", "thresholds", "limits"),
    "architecture": _without_step("depcruise src --config .dependency-cruiser.cjs"),
}


def test_the_scratch_repo_is_green_before_anything_is_planted(repo: Repo) -> None:
    _green(repo)
    assert {k: v for k, v in _rows(repo).items() if v is not Verdict.PASSING} == {}


@pytest.mark.parametrize("planted", sorted(_PLANTED))
def test_each_planted_defect_turns_its_node_row_red(repo: Repo, planted: str) -> None:
    _green(repo)
    _PLANTED[planted](repo)
    role = planted.removesuffix("-in-the-gate")
    assert _rows(repo)[f"stack.node.{role}"] in _NOT_PASSING


def test_one_wording_of_the_rule_that_earns_evidenced_in_every_place_it_is_written() -> None:
    wording = stack.EVIDENCED_RULE
    assert wording == "a second repo runs the set red and green through its own gate"
    assert wording in (PROFILE_DIR / "node.toml").read_text(encoding="utf-8")
    assert wording in (PROFILE_DIR / "python-uv.toml").read_text(encoding="utf-8")
    assert wording in stack.PROVISIONAL_NOTE
