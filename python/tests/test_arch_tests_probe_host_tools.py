from __future__ import annotations

import ast
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from any_arch import Rule, check, plant

if TYPE_CHECKING:
    from collections.abc import Iterator

    from any_arch import Hit, Source

_ROOT = Path(__file__).resolve().parent.parent

_VERSIONED = frozenset({"pnpm", "node", "npm", "npx", "yarn", "bun", "deno", "biome", "uv", "prek"})


def _is_which(func: ast.expr) -> bool:
    return (
        isinstance(func, ast.Attribute) and func.attr == "which" and isinstance(func.value, ast.Name) and func.value.id == "shutil"
    ) or (isinstance(func, ast.Name) and func.id == "which")


def _bare_which(source: Source) -> Iterator[Hit]:
    for node in ast.walk(source.tree):
        if (
            isinstance(node, ast.Call)
            and _is_which(node.func)
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value in _VERSIONED
        ):
            yield source.rel, node.lineno


BARE_WHICH = Rule(
    "tests-probe-host-tools",
    "ask `any_proc.testing.runnable_tool(name)` (None: skip), not `shutil.which(name)`: a version-manager shim may not start",
    _bare_which,
    {},
    scope=("{member}/tests/**/*.py", "tests/**/*.py"),
)

_PLANTED = {
    1: 'pnpm = shutil.which("pnpm")',
    2: 'node = shutil.which("node") or "node"',
    3: 'skip = pytest.mark.skipif(shutil.which("biome") is None, reason="x")',
    4: 'uv = which("uv")',
    5: 'found = os.environ.get("X") or shutil.which("prek")',
}
_CLEAN = [
    'git = shutil.which("git")',
    'just = shutil.which("just")',
    "tool = shutil.which(name)",
    'pnpm = runnable_tool("pnpm")',
    'sh = shutil.which("sh") or "sh"',
]


def test_each_planted_call_is_seen_and_the_clean_ones_are_not(tmp_path: Path) -> None:
    code = "\n".join([*_PLANTED.values(), *_CLEAN]) + "\n"
    path = "packages/pkg/tests/test_x.py"
    assert plant(BARE_WHICH, tmp_path, code, path) == {path: list(_PLANTED)}


def test_a_bare_which_of_a_versioned_tool_fails_the_rule(tmp_path: Path) -> None:
    (tmp_path / "packages/pkg/tests").mkdir(parents=True)
    (tmp_path / "packages/pkg/tests/test_x.py").write_text('import shutil\nnode = shutil.which("node")\n', encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers=["packages/*"]\n')
    (tmp_path / "packages/pkg/pyproject.toml").write_text('[project]\nname="pkg"\n')
    with pytest.raises(AssertionError, match="runnable_tool"):
        check(BARE_WHICH, tmp_path)


def test_no_test_asks_which_alone_for_a_version_manager_tool() -> None:
    check(BARE_WHICH, _ROOT)
