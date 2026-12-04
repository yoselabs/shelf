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
_METHODS = {"write_text", "write_bytes", "mkdir", "touch", "unlink", "rename", "replace", "rmdir", "symlink_to", "hardlink_to", "chmod"}
_OS = {"remove", "unlink", "rename", "replace", "rmdir", "removedirs", "makedirs", "mkdir", "symlink", "link", "truncate", "chmod"}
_SHUTIL_DEST = {"copy", "copy2", "copyfile", "copyfileobj", "copymode", "copystat", "copytree"}  # the destination (2nd argument) is written
_SHUTIL_ANY = {"move", "rmtree"}  # the source goes away too
_ROOT_NAMES = {"root", "repo_root", "repo", "here", "src", "tests_dir", "pkg_dir", "package_dir"}  # what an imported tree root is called


def _from_tree(node: ast.AST, names: set[str]) -> bool:
    """True when the expression is built from `__file__`, the working directory or a name known to be in the tree."""
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and (n.id == "__file__" or n.id in names):
            return True
        if isinstance(n, ast.Attribute) and n.attr in {"cwd", "getcwd"}:
            return True
    return False


def _bindings(node: ast.AST) -> list[tuple[ast.AST, ast.AST]]:
    """(target, value) pairs a statement binds: assignment, loop variable, `with ... as`, walrus."""
    if isinstance(node, ast.Assign):
        return [(t, node.value) for t in node.targets]
    if isinstance(node, ast.AnnAssign) and node.value is not None:
        return [(node.target, node.value)]
    if isinstance(node, ast.For | ast.AsyncFor):
        return [(node.target, node.iter)]
    if isinstance(node, ast.withitem) and node.optional_vars is not None:
        return [(node.optional_vars, node.context_expr)]
    if isinstance(node, ast.NamedExpr):
        return [(node.target, node.value)]
    return []


def _scope_nodes(scope: ast.AST) -> Iterator[ast.AST]:
    """The nodes of one scope: a function's own, or the module's outside every function."""
    todo = list(ast.iter_child_nodes(scope))
    while todo:
        node = todo.pop()
        yield node
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            todo.extend(ast.iter_child_nodes(node))


def _tree_names(scope: ast.AST, inherited: set[str]) -> set[str]:
    """Names this scope binds from the tree (or imports as a tree root), on top of the enclosing scope's, to a fixed point."""
    nodes = list(_scope_nodes(scope))
    names = set(inherited) | {
        a.asname or a.name
        for n in nodes
        if isinstance(n, ast.ImportFrom)
        for a in n.names
        if (a.asname or a.name).lstrip("_").lower() in _ROOT_NAMES
    }
    while True:
        before = len(names)
        for node in nodes:
            for target, value in _bindings(node):
                if _from_tree(value, names):
                    names.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name))
        if len(names) == before:
            return names


def _arg(call: ast.Call, position: int, name: str) -> ast.AST | None:
    return call.args[position] if len(call.args) > position else next((k.value for k in call.keywords if k.arg == name), None)


def _writing_mode(call: ast.Call, position: int) -> bool:
    """True unless the `mode` of an `open` is a constant that only reads (absent: reads)."""
    mode = _arg(call, position, "mode")
    if mode is None:
        return False
    return not (isinstance(mode, ast.Constant) and isinstance(mode.value, str) and not set(mode.value) & set("wax+"))


def _writes_tree(call: ast.Call, names: set[str]) -> bool:
    fn = call.func
    if isinstance(fn, ast.Attribute):
        owner = fn.value.id if isinstance(fn.value, ast.Name) else ""
        if owner == "shutil":
            targets = [_arg(call, 1, "dst")] if fn.attr in _SHUTIL_DEST else [*call.args] if fn.attr in _SHUTIL_ANY else []
            return any(t is not None and _from_tree(t, names) for t in targets)
        if owner == "os" and fn.attr in _OS:
            return any(_from_tree(a, names) for a in call.args[:2])
        if fn.attr == "open" and _from_tree(fn.value, names):  # Path.open(mode)
            return _writing_mode(call, 0)
        return fn.attr in _METHODS and _from_tree(fn.value, names)
    if isinstance(fn, ast.Name) and fn.id == "open" and call.args:
        return _from_tree(call.args[0], names) and _writing_mode(call, 1)
    return False


def _writes(source: Source) -> Iterator[Hit]:
    module = _tree_names(source.tree, set())
    scopes: list[tuple[ast.AST, set[str]]] = [(source.tree, module)]
    scopes += [(f, _tree_names(f, module)) for f in ast.walk(source.tree) if isinstance(f, ast.FunctionDef | ast.AsyncFunctionDef)]
    for scope, names in scopes:
        for node in _scope_nodes(scope):
            if isinstance(node, ast.Call) and _writes_tree(node, names):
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


# (snippet, the line of it the sink is on)
_PLANTED = [
    ("ROWS.with_name('x').write_text('y')", 1),
    ("open(HERE / 'q', 'w')", 1),
    ("open(HERE / 'q', mode='a')", 1),
    ("(HERE / 'q').open('w')", 1),
    ("(HERE / 'q').open(mode='x')", 1),
    ("shutil.copy(tmp_path / 'a', HERE / 'b')", 1),
    ("shutil.copytree(tmp_path, dst=HERE / 'b')", 1),
    ("shutil.rmtree(HERE / 'b')", 1),
    ("shutil.move(HERE / 'a', tmp_path)", 1),
    ("os.remove(HERE / 'a')", 1),
    ("os.unlink(ROWS)", 1),
    ("os.rename(HERE / 'a', tmp_path / 'b')", 1),
    ("for p in HERE.glob('*.py'):\n    p.unlink()", 2),
    ("from tests.helpers import ROOT\nROOT.joinpath('a').write_text('y')", 2),
    ("with open(HERE / 'q', 'w') as f:\n    f.write('y')", 1),
    ("Path.cwd().joinpath('a').mkdir()", 1),
]
_CLEAN = [
    "open(HERE / 'q').read()",
    "open(HERE / 'q', 'r')",
    "(HERE / 'q').open('rb')",
    "ROWS.read_text()",
    "(tmp_path / 'z').write_text('y')",
    "shutil.copy(HERE / 'a', tmp_path / 'b')",
    "os.remove(tmp_path / 'a')",
    "for q in tmp_path.glob('*'):\n    q.unlink()",
]


def test_each_planted_write_is_seen_and_a_read_or_a_tmp_write_is_not(tmp_path: Path) -> None:
    lines = ["import os", "import shutil", "from pathlib import Path", "HERE = Path(__file__).parent", "ROWS = HERE / 'rows.py'"]
    expected: list[int] = []
    for snippet, sink in _PLANTED:
        expected.append(len(lines) + sink)
        lines += snippet.split("\n")
    for snippet in _CLEAN:
        lines += snippet.split("\n")
    found = plant(WRITES_TREE, tmp_path, "\n".join(lines) + "\n", "packages/pkg/tests/test_x.py")
    assert found == {"packages/pkg/tests/test_x.py": expected}
