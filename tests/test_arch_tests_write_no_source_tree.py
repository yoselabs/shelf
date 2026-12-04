"""A test writes nothing into the repo's tree: its scratch goes under `tmp_path` or a temp directory.

A file a test makes beside the code is seen by every scan and every other suite running at the same moment (2026-12-04: any-plan's
scratch `rows_open_<pid>.py` was deleted between an arch scan's glob and its read and failed an unrelated test, now one run in several).
The check is static: a name built from `__file__` (directly or through other names in the same file) that a call writes, creates,
renames or deletes through. Each row is a file that does it on purpose, with the reason; a new one never joins.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import TYPE_CHECKING

from any_arch import Rule, check, plant, rows

if TYPE_CHECKING:
    from collections.abc import Iterator

    from any_arch import Hit, Source

_ROOT = Path(__file__).resolve().parent.parent
_WRITES = {"write_text", "write_bytes", "mkdir", "touch", "unlink", "rename", "replace", "rmdir", "symlink_to"}


def _from_file(node: ast.AST, names: set[str]) -> bool:
    return any(isinstance(n, ast.Name) and (n.id == "__file__" or n.id in names) for n in ast.walk(node))


def _tree_names(tree: ast.AST) -> set[str]:
    """Names assigned from `__file__` or from another such name, to a fixed point."""
    names: set[str] = set()
    while True:
        before = len(names)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None and _from_file(node.value, names):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names.update(t.id for t in targets if isinstance(t, ast.Name))
        if len(names) == before:
            return names


def _writes(source: Source) -> Iterator[Hit]:
    names = _tree_names(source.tree)
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Call):
            continue
        method = isinstance(node.func, ast.Attribute) and node.func.attr in _WRITES and _from_file(node.func.value, names)
        opened = isinstance(node.func, ast.Name) and node.func.id == "open" and node.args and _from_file(node.args[0], names)
        if method or opened:
            yield source.rel, node.lineno


_ALLOWED = rows(
    "kept: regenerates the golden files, only when the file is run as a script with --regen; never under pytest",
    ("packages/any-agent/tests/test_codex_events.py", 1),
)

WRITES_TREE = Rule(
    "tests-write-no-source-tree",
    "write the scratch file under tmp_path, not beside the test",
    _writes,
    _ALLOWED,
    kinds=("kept",),
    scope=("packages/*/tests/**/*.py", "tests/**/*.py"),
)


def test_tests_write_into_the_tree_only_where_a_row_says_so() -> None:
    check(WRITES_TREE, _ROOT)


def test_a_planted_write_beside_the_test_is_seen_through_its_names_and_a_tmp_write_is_not(tmp_path: Path) -> None:
    code = (
        "from pathlib import Path\nHERE = Path(__file__).parent\nROWS = HERE / 'rows.py'\n"
        "def t(tmp_path):\n    ROWS.with_name('x').write_text('y')\n    (tmp_path / 'z').write_text('y')\n    open(HERE / 'q', 'w')\n"
    )
    assert plant(WRITES_TREE, tmp_path, code, "packages/pkg/tests/test_x.py") == {"packages/pkg/tests/test_x.py": [5, 7]}
