"""The `size` gate step: Python files and functions stay under the caps `[tool.shelf-size]` declares.

    [tool.shelf-size]
    code-file = 400   # source lines per file
    function = 80     # per function, decorators included
    test-file = 800   # a file with a `tests` folder in its path

A source line is a physical line a token other than a comment, newline, indent or end marker spans, minus the lines of every module,
class and function docstring: blanks, comments and docstrings count zero, a call over five lines counts five. The same count task-loop
enforced. The step reads the files changed against the upstream (`gate_py.changed`; every tracked file when that cannot be told), so an
old oversized file is not a baseline to excuse: touch it and it must fit. A table with a missing or non-integer key fails; no cap has a
hidden default.
"""

from __future__ import annotations

import argparse
import ast
import io
import subprocess
import sys
import tokenize
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import gate_py
from blueprint.model import toml_table

if TYPE_CHECKING:
    from collections.abc import Iterator

KEYS = ("code-file", "function", "test-file")
_SKIP = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING, tokenize.ENDMARKER}
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
_TIMEOUT = 600.0  # seconds one git call may take


def _children(node: ast.AST) -> Iterator[ast.AST]:
    yield from getattr(node, "body", ())
    for handler in getattr(node, "handlers", ()):
        yield from handler.body
    yield from getattr(node, "orelse", ())
    yield from getattr(node, "finalbody", ())
    for case in getattr(node, "cases", ()):
        yield from case.body


def source_lines(text: str, tree: ast.Module) -> set[int]:
    """The line numbers of `text` that count: token lines, less docstring lines."""
    lines: set[int] = set()
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type not in _SKIP:
            lines.update(range(tok.start[0], tok.end[0] + 1))
    pending: list[ast.AST] = [tree]
    while pending:
        node = pending.pop()
        pending.extend(_children(node))
        if isinstance(node, (ast.Module, ast.ClassDef, *_DEFS)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                lines.difference_update(range(first.lineno, (first.end_lineno or first.lineno) + 1))
    return lines


def _defs(node: ast.AST, prefix: str = "") -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    for child in _children(node):
        if isinstance(child, _DEFS):
            yield prefix + child.name, child
            yield from _defs(child, f"{prefix}{child.name}.")
        elif isinstance(child, ast.ClassDef):
            yield from _defs(child, f"{prefix}{child.name}.")
        else:
            yield from _defs(child, prefix)


def measure(text: str) -> tuple[int, dict[str, int]]:
    """`(source lines of the file, source lines of each function by dotted name)`."""
    tree = ast.parse(text)
    lines = source_lines(text, tree)
    sizes: dict[str, int] = {}
    for name, node in _defs(tree):
        start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
        sizes[name] = max(len(lines.intersection(range(start, (node.end_lineno or node.lineno) + 1))), sizes.get(name, 0))
    return len(lines), sizes


def caps(repo: Path) -> tuple[dict[str, int], list[str]]:
    """`[tool.shelf-size]` of the Python stack's pyproject.toml, and one line per key missing or not an integer."""
    table = toml_table(tomllib.loads(gate_py.manifest(repo).read_text(encoding="utf-8")), "tool", "shelf-size")
    found = {k: v for k in KEYS if isinstance(v := table.get(k), int) and not isinstance(v, bool) and v > 0}
    return found, [f"[tool.shelf-size] `{k}` must be a positive integer" for k in KEYS if k not in found]


def problems(repo: Path, paths: list[str], limits: dict[str, int]) -> list[str]:
    """One line per file or function over its cap."""
    found: list[str] = []
    for rel in paths:
        total, sizes = measure((repo / rel).read_text(encoding="utf-8"))
        cap = limits["test-file"] if "tests" in rel.split("/") else limits["code-file"]
        if total > cap:
            found.append(f"{rel}: {total} source lines > {cap}")
        found += [f"{rel}:{name}: {size} source lines > {limits['function']}" for name, size in sizes.items() if size > limits["function"]]
    return found


def _tracked(repo: Path) -> list[str]:
    done = subprocess.run(["git", "ls-files", "-z", "*.py"], cwd=repo, capture_output=True, text=True, check=True, timeout=_TIMEOUT)
    return sorted(p for p in done.stdout.split("\0") if p)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--scope", choices=("changed", "all"), default="changed")
    arguments = parser.parse_args(argv)
    repo = arguments.repo
    limits, bad = caps(repo)
    if bad:
        sys.stderr.write("".join(f"size: {line}\n" for line in bad))
        return 1
    selected = gate_py.changed(repo, ["*.py"], (), scope=arguments.scope) if arguments.scope == "changed" else None
    paths = [p for p in (selected if selected is not None else _tracked(repo)) if (repo / p).is_file()]
    found = problems(repo, paths, limits)
    sys.stderr.write("".join(f"size: {line}\n" for line in found))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
