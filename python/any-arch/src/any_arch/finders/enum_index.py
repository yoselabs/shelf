from __future__ import annotations

import ast
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from any_arch.source import Source

ENUM_BASES = frozenset({"enum.Enum", "enum.IntEnum", "enum.StrEnum", "enum.Flag", "enum.IntFlag"})


def module_parts(rel: str) -> tuple[str, ...]:
    parts = Path(rel).with_suffix("").parts
    return parts[parts.index("src") + 1 :] if "src" in parts else parts


def reference(node: ast.expr, module: str, aliases: dict[str, str]) -> str:
    if isinstance(node, ast.Name):
        return aliases.get(node.id, f"{module}.{node.id}")
    if isinstance(node, ast.Attribute):
        return f"{reference(node.value, module, aliases)}.{node.attr}"
    if isinstance(node, ast.Subscript):
        return reference(node.value, module, aliases)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return reference(ast.parse(node.value, mode="eval").body, module, aliases)
    return ""


def imports(tree: ast.Module, base: list[str]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                aliases[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            prefix = node.module or ""
            if node.level:
                prefix = ".".join(base[: len(base) - node.level + 1] + ([prefix] if prefix else []))
            aliases.update({alias.asname or alias.name: f"{prefix}.{alias.name}" for alias in node.names})
    return aliases


class Index:
    def __init__(self, sources: Sequence[Source]) -> None:
        self.modules: dict[str, tuple[str, ast.Module, dict[str, str]]] = {}
        self.fields: dict[str, dict[str, str]] = {}
        self.bases: dict[str, set[str]] = {}
        self.returns: dict[str, str] = {}
        for source in sources:
            parts = module_parts(source.rel)
            module = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
            aliases = imports(source.tree, list(parts[:-1]))
            self.modules[source.rel] = module, source.tree, aliases
            for node in source.tree.body:
                if isinstance(node, ast.ClassDef):
                    name = f"{module}.{node.name}"
                    self.bases[name] = {reference(base, module, aliases) for base in node.bases}
                    self.fields[name] = {
                        field.target.id: reference(field.annotation, module, aliases)
                        for field in node.body
                        if isinstance(field, ast.AnnAssign) and isinstance(field.target, ast.Name)
                    }
                    self.index_returns(node.body, name, module, aliases)
            self.index_returns(source.tree.body, module, module, aliases)
        self.enums = self.descendants(set(ENUM_BASES))
        self.non_enums: set[str] = set()
        while pending := {name for name, bases in self.bases.items() if bases <= self.non_enums} - self.non_enums:
            self.non_enums.update(pending)

    def index_returns(self, body: list[ast.stmt], prefix: str, module: str, aliases: dict[str, str]) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns:
                self.returns[f"{prefix}.{node.name}"] = reference(node.returns, module, aliases)

    def descendants(self, roots: set[str]) -> set[str]:
        found = roots.copy()
        while pending := {name for name, bases in self.bases.items() if bases & found} - found:
            found.update(pending)
        return found
