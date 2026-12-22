"""The toolchain seam: no gate module starts a stack tool by naming the interpreter itself."""

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

import blueprint
from blueprint.toolchain import for_stack

_ENGINE = {"gate_runner", "gate_runner_python", "blueprint", "blueprint.unit_runner"}  # the engine, not a stack tool: moves with the engine
_OWNERS = {"toolchain_python.py", "toolchain.py"}


def _is_interpreter(node: ast.expr) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == "executable" and isinstance(node.value, ast.Name) and node.value.id == "sys"


def _direct_tool_calls(root: Path) -> list[str]:
    found = []
    for path in sorted(root.rglob("*.py")):
        if path.name in _OWNERS:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.List) and len(node.elts) >= 3 and _is_interpreter(node.elts[0]):
                flag, tool = node.elts[1], node.elts[2]
                if isinstance(flag, ast.Constant) and flag.value == "-m" and not (isinstance(tool, ast.Constant) and tool.value in _ENGINE):
                    found.append(f"{path.name}:{node.lineno}")
    return found


def test_no_module_starts_a_stack_tool_with_the_interpreter_directly() -> None:
    spec = importlib.util.find_spec("gate_runner_python")
    assert spec is not None
    assert spec.origin is not None
    roots = [Path(blueprint.__file__).parent, Path(spec.origin).parent]
    assert [hit for root in roots for hit in _direct_tool_calls(root)] == []


def test_python_toolchain_runs_a_tool_as_a_module_of_this_interpreter(tmp_path: Path) -> None:
    assert for_stack("python").argv("ruff", tmp_path) == [sys.executable, "-m", "ruff"]
    assert for_stack("python").argv("codespell", tmp_path) == [sys.executable, "-m", "codespell_lib"]
