"""One lexical scope's bindings: a name written twice in a scope is forgotten, so the finder never guesses its type."""

from __future__ import annotations

import ast
from typing import override

from any_arch.finders.enum_index import reference

type Binding = str | ast.expr | None


class Bindings(ast.NodeVisitor):
    """Collect one lexical scope, conservatively forgetting multiply written names."""

    def __init__(self, module: str, aliases: dict[str, str]) -> None:
        self.module, self.aliases = module, aliases
        self.values: dict[str, Binding] = {}

    def bind(self, name: str, value: Binding) -> None:
        self.values[name] = None if name in self.values else value

    @override
    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.bind(node.id, None)

    @override
    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.bind(target.id, node.value)
            else:
                self.visit(target)
        self.visit(node.value)

    @override
    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if isinstance(node.target, ast.Name):
            self.bind(node.target.id, reference(node.annotation, self.module, self.aliases))
        if node.value:
            self.visit(node.value)

    @override
    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.bind(node.name, None)

    @override
    def visit_AsyncFunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.visit_FunctionDef(node)

    @override
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.bind(node.name, None)

    @override
    def visit_Lambda(self, node: ast.Lambda) -> None:
        pass

    @override
    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.bind(alias.asname or alias.name.split(".")[0], None)

    @override
    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            self.bind(alias.asname or alias.name, None)

    @override
    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self.bind(node.name, None)
        self.generic_visit(node)

    @override
    def visit_MatchAs(self, node: ast.MatchAs | ast.MatchStar) -> None:
        if node.name:
            self.bind(node.name, None)
        self.generic_visit(node)

    @override
    def visit_MatchStar(self, node: ast.MatchAs | ast.MatchStar) -> None:
        self.visit_MatchAs(node)

    @override
    def visit_MatchMapping(self, node: ast.MatchMapping) -> None:
        if node.rest:
            self.bind(node.rest, None)
        self.generic_visit(node)
