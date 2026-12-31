from __future__ import annotations

import ast
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass
class References:
    files: set[Path] = field(default_factory=set)
    unresolved: list[str] = field(default_factory=list)


class ReferenceResolver:
    def __init__(self, repo: Path, file: Path, tree: ast.AST, module: Callable[[list[str]], Path | None]) -> None:
        self.repo, self.file, self.module = repo, file, module
        self.aliases: dict[str, str] = {}
        self.values: dict[str, list[ast.expr]] = {}
        self.parameters = {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}
        self.result = References()
        self.parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        self.temp_names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.aliases[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    self.aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self.values.setdefault(target.id, []).append(node.value)

    def name(self, node: ast.expr) -> str:
        if isinstance(node, ast.Name):
            return self.aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            return f"{self.name(node.value)}.{node.attr}"
        return ""

    def value(self, node: ast.expr | None, seen: frozenset[str] = frozenset()) -> str | Path | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            if node.id == "__file__":
                return self.file
            values = self.values.get(node.id, [])
            if node.id in self.parameters:
                return None
            if len(values) == 1 and node.id not in seen:
                return self.value(values[0], seen | {node.id})
        return self.path_value(node, seen)

    def path_value(self, node: ast.expr | None, seen: frozenset[str]) -> str | Path | None:
        if isinstance(node, ast.BinOp):
            left, right = self.value(node.left, seen), self.value(node.right, seen)
            if left is not None and isinstance(right, str):
                if isinstance(node.op, ast.Div):
                    return Path(left) / right
                if isinstance(node.op, ast.Add) and isinstance(left, str):
                    return left + right
        if isinstance(node, ast.Attribute) and node.attr == "parent":
            base = self.value(node.value, seen)
            return Path(base).parent if base is not None else None
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "parents":
            base = self.value(node.value.value, seen)
            if base is not None and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int):
                parents = Path(base).parents
                return parents[node.slice.value] if 0 <= node.slice.value < len(parents) else None
        return self.call_value(node, seen)

    def call_value(self, node: ast.expr | None, seen: frozenset[str]) -> str | Path | None:
        if isinstance(node, ast.Call):
            name = self.name(node.func)
            if name in {"Path", "pathlib.Path", "str"} and len(node.args) == 1:
                return self.value(node.args[0], seen)
            if isinstance(node.func, ast.Attribute) and node.func.attr in {"resolve", "absolute"}:
                base = self.value(node.func.value, seen)
                return (self.repo / base).resolve() if base is not None else None
        return None

    def temporary(self, node: ast.expr | None, seen: frozenset[str] = frozenset()) -> bool:
        if isinstance(node, ast.Name) and node.id not in seen:
            if node.id in self.temp_names and node.id not in self.values:
                return True
            values = self.values.get(node.id, [])
            return len(values) == 1 and self.temporary(values[0], seen | {node.id})
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            right = self.value(node.right, seen)
            return (
                isinstance(right, str)
                and not Path(right).is_absolute()
                and ".." not in Path(right).parts
                and self.temporary(node.left, seen)
            )
        if isinstance(node, ast.Call) and self.name(node.func) in {"Path", "pathlib.Path", "str"} and len(node.args) == 1:
            return self.temporary(node.args[0], seen)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            return (
                self.name(node.func) == "tmp_path_factory.mktemp"
                or (self.name(node.func) == "tempfile.mkdtemp" and not node.args and not node.keywords)
                or (node.func.attr == "absolute" and self.temporary(node.func.value, seen))
            )
        return False

    def module_input(self, value: str | Path, kind: str) -> bool:
        parts = str(value).split(".")
        if kind == "attribute":
            parts.pop()
        while parts:
            target = self.module(parts)
            if target is not None:
                self.result.files.add(target)
                if kind == "execution" and target.name == "__init__.py":
                    return self.package_entry(target)
                return True
            if kind != "attribute":
                break
            parts.pop()
        return False

    def package_entry(self, target: Path) -> bool:
        main = target.with_name("__main__.py")
        if not main.is_file():
            return False
        self.result.files.add(main)
        return True

    def reference(self, node: ast.expr | None, call: ast.Call, kind: str) -> None:
        value = self.value(node)
        if value is not None:
            if kind != "file":
                if self.module_input(value, kind):
                    return
            else:
                target = (self.repo / value).resolve()
                if target.is_relative_to(self.repo.resolve()) and target.is_file():
                    self.result.files.add(target)
                    return
        if not self.temporary(node):
            self.result.unresolved.append(f"{self.file.relative_to(self.repo)}:{call.lineno}: {self.name(call.func)}")

    def read(self, node: ast.Call) -> None:
        builtin = self.name(node.func) in {"open", "io.open"}
        attr = node.func.attr if isinstance(node.func, ast.Attribute) else ""
        index = int(builtin)
        keywords = {kw.arg: kw.value for kw in node.keywords}
        mode = self.value(keywords.get("mode"))
        if mode is None and len(node.args) > index and (builtin or attr == "open"):
            mode = self.value(node.args[index])
        if isinstance(mode, str) and any(c in mode for c in "wax") and "+" not in mode:
            return
        arg = node.args[0] if node.args else keywords.get("file")
        self.reference(arg if builtin else node.func.value if isinstance(node.func, ast.Attribute) else None, node, kind="file")

    def subprocess(self, node: ast.Call) -> None:
        if any(kw.arg in {"cwd", "shell"} for kw in node.keywords):
            self.reference(None, node, kind="file")
            return
        arg = node.args[0] if node.args else next((kw.value for kw in node.keywords if kw.arg == "args"), None)
        literal = self.value(arg)
        if isinstance(literal, str):
            arg = ast.List(elts=[ast.Constant(v) for v in shlex.split(literal)])
        if isinstance(arg, (ast.List, ast.Tuple)):
            args = list(arg.elts)
            values = [self.value(a) for a in args]
            if "-c" in values:
                self.reference(None, node, kind="file")
                return
            if "-m" in values and values.index("-m") + 1 < len(args):
                self.reference(args[values.index("-m") + 1], node, kind="execution")
                return
            scripts = [a for a, v in zip(args, values, strict=True) if isinstance(v, (str, Path)) and str(v).endswith(".py")]
            if scripts:
                for script in scripts:
                    self.reference(script, node, kind="file")
                return
        self.reference(None, node, kind="file")

    def call(self, node: ast.Call) -> None:
        parent: ast.AST | None = node
        while parent is not None and not isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
            parent = self.parents.get(parent)
        self.temp_names = (
            {a.arg for a in parent.args.args if a.arg == "tmp_path"}
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)) and parent.name.startswith("test_")
            else set()
        )
        name = self.name(node.func)
        attr = node.func.attr if isinstance(node.func, ast.Attribute) else ""
        arg = node.args[0] if node.args else None
        keywords = {kw.arg: kw.value for kw in node.keywords}
        if (
            name.endswith((".patch", ".patch.multiple"))
            or name == "patch"
            or (attr == "setattr" and len(node.args) == len(("target", "value")))
        ):
            self.reference(arg or keywords.get("target"), node, kind="attribute")
        elif name in {"importlib.import_module", "__import__", "runpy.run_module"}:
            self.reference(arg, node, kind="module")
        elif name.endswith("spec_from_file_location"):
            self.reference(node.args[1] if len(node.args) > 1 else keywords.get("location"), node, kind="file")
        elif name == "runpy.run_path":
            self.reference(arg or keywords.get("path_name"), node, kind="file")
        elif name in {"open", "io.open"} or attr in {"open", "read_text", "read_bytes"}:
            self.read(node)
        elif name in {"subprocess.run", "subprocess.Popen", "subprocess.call", "subprocess.check_call", "subprocess.check_output"}:
            self.subprocess(node)


def references(repo: Path, file: Path, data: bytes, module: Callable[[list[str]], Path | None]) -> References:
    try:
        tree = ast.parse(data.decode("utf-8"))
    except (SyntaxError, UnicodeError, ValueError) as exc:
        return References(unresolved=[f"{file.relative_to(repo)}:1: cannot parse references: {exc}"])
    resolver = ReferenceResolver(repo, file, tree, module)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            try:
                resolver.call(node)
            except ValueError as exc:
                resolver.result.unresolved.append(f"{file.relative_to(repo)}:{node.lineno}: cannot parse reference: {exc}")
    return resolver.result
