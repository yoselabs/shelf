from __future__ import annotations

import ast
import importlib
from typing import TYPE_CHECKING

from any_arch import Rule, check
from gate_runner_python.rules import Rules

if TYPE_CHECKING:
    from pathlib import Path


def modules(root: Path) -> list[str]:
    return sorted(path.stem for path in (root / "tests").glob("test_arch_*.py"))


def module_problems(root: Path, stem: str) -> list[str]:
    module = importlib.import_module(f"tests.{stem}")
    found = self_test_problems(root, stem)
    if callable(own := getattr(module, "scan", None)):
        found += [f"{stem}.py: {problem}" for problem in own(root)]
    for rule in (value for value in vars(module).values() if isinstance(value, Rule)):
        try:
            check(rule, root)
        except AssertionError as error:
            found.append(f"{stem}.py: {error}")
    return found


def problems(root: Path) -> list[str]:
    return [problem for stem in modules(root) for problem in module_problems(root, stem)]


_READS = frozenset(
    {"open", "read_text", "read_bytes", "glob", "rglob", "iterdir", "is_dir", "is_file", "exists", "stat", "scandir", "walk", "check"}
)
_CHECK_ARITY = 2
_PURE_CALLS = frozenset(
    {
        "all",
        "any",
        "bool",
        "dict",
        "enumerate",
        "frozenset",
        "getattr",
        "isinstance",
        "len",
        "list",
        "map",
        "max",
        "min",
        "range",
        "set",
        "sorted",
        "str",
        "sum",
        "tuple",
        "zip",
        "defaultdict",
        "int",
        "float",
        "repr",
        "relative_to",
        "as_posix",
        "split",
        "rsplit",
        "startswith",
        "endswith",
        "removeprefix",
        "removesuffix",
        "get",
        "items",
        "values",
        "keys",
        "strip",
        "lstrip",
        "rstrip",
        "add",
        "update",
        "append",
        "extend",
        "lower",
        "upper",
        "join",
        "count",
    }
)


def _reads_tree(
    function: ast.FunctionDef | ast.AsyncFunctionDef, functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef], seen: set[str]
) -> bool:
    if function.name in seen:
        return False
    seen.add(function.name)
    for call in (node for node in ast.walk(function) if isinstance(node, ast.Call)):
        if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name) and call.func.value.id == "ast":
            continue
        name = call.func.id if isinstance(call.func, ast.Name) else call.func.attr if isinstance(call.func, ast.Attribute) else ""
        if (
            name in _READS
            or (name in functions and _reads_tree(functions[name], functions, seen))
            or (name not in functions and name not in _PURE_CALLS)
        ):
            return True
    return False


def _scanned_check(function: ast.FunctionDef | ast.AsyncFunctionDef, tree: ast.Module) -> bool:
    if not (
        len(function.body) == 1
        and isinstance(function.body[0], ast.Expr)
        and isinstance(call := function.body[0].value, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "check"
        and len(call.args) == _CHECK_ARITY
        and isinstance(call.args[0], ast.Name)
    ):
        return False
    exported = {
        target.id
        for node in tree.body
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "Rule"
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    if call.args[0].id in exported:
        return True
    return any(
        isinstance(decorator, ast.Call)
        and len(decorator.args) == _CHECK_ARITY
        and isinstance(decorator.args[0], ast.Constant)
        and decorator.args[0].value == call.args[0].id
        and isinstance(decorator.args[1], ast.List)
        and bool(decorator.args[1].elts)
        and all(isinstance(value, ast.Name) and value.id in exported for value in decorator.args[1].elts)
        for decorator in function.decorator_list
    )


def self_test_problems(root: Path, stem: str) -> list[str]:
    rules = Rules.load(root)
    if not any(pattern.startswith("!") and pattern.endswith("/src/*") for pattern in rules.repo_reads.get(f"{stem}.py", ())):
        return []
    tree = ast.parse((root / "tests" / f"{stem}.py").read_text(encoding="utf-8"))
    functions = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)}
    return [
        f"{stem}.py:{function.lineno}: {name} reads a real tree outside arch-scans; "
        "restore its broad repo-reads key or expose the check as a scan"
        for name, function in functions.items()
        if name.startswith("test_")
        and not {"tmp_path", "tmpdir", "tmp_path_factory"} & {arg.arg for arg in function.args.args}
        and not _scanned_check(function, tree)
        and _reads_tree(function, functions, set())
    ]
