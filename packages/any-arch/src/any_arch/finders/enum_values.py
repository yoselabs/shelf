"""The finder for `.value` read off an enum outside its codec modules; a receiver that cannot be resolved counts, so it fails closed."""

from __future__ import annotations

import ast
from collections import Counter
from fnmatch import fnmatch
from functools import lru_cache
from typing import TYPE_CHECKING, override

from any_arch.finders.enum_bindings import Binding, Bindings
from any_arch.finders.enum_index import Index, reference

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from any_arch.rule import Hit
    from any_arch.source import Corpus, Source


class Scanner(ast.NodeVisitor):
    def __init__(self, index: Index, path: str) -> None:
        self.index, self.path = index, path
        self.module, self.tree, self.aliases = index.modules[path]
        module_bindings = Bindings(self.module, self.aliases)
        for statement in self.tree.body:
            if isinstance(statement, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                module_bindings.bind(statement.name, f"{self.module}.{statement.name}")
            elif not isinstance(statement, (ast.Import, ast.ImportFrom)):
                module_bindings.visit(statement)
        self.bindings = module_bindings.values
        self.symbols: list[str] = []
        self.class_scopes: dict[str, dict[str, Binding]] = {}
        self.occurrences: Counter[str] = Counter()
        self.sites: dict[str, int] = {}

    def resolve(self, node: ast.expr, seen: frozenset[str] = frozenset()) -> str:
        result = ""
        if isinstance(node, ast.Name):
            binding = self.bindings.get(node.id, reference(node, self.module, self.aliases))
            if node.id not in seen:
                result = binding if isinstance(binding, str) else self.resolve(binding, seen | {node.id}) if binding else ""
        elif isinstance(node, ast.Attribute):
            owner = self.resolve(node.value, seen)
            result = self.index.fields.get(owner, {}).get(node.attr, owner if owner in self.index.enums else f"{owner}.{node.attr}")
        elif isinstance(node, ast.Call):
            callee = self.resolve(node.func, seen)
            result = callee if callee in self.index.fields else self.index.returns.get(callee, "")
        return result

    @override
    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr == "value":
            receiver = self.resolve(node.value)
            ordinary = receiver in self.index.non_enums and "value" in self.index.fields[receiver]
            if not ordinary:
                key = f"{self.path}|{'.'.join(self.symbols) or '<module>'}|{ast.unparse(node.value)}"
                self.occurrences[key] += 1
                self.sites[f"{key}|{self.occurrences[key]}"] = node.lineno
        self.generic_visit(node)

    @override
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for expression in [*node.decorator_list, *node.bases, *[keyword.value for keyword in node.keywords]]:
            self.visit(expression)
        previous = self.bindings
        self.symbols.append(node.name)
        self.class_scopes[".".join(self.symbols)] = previous
        local = Bindings(self.module, self.aliases)
        for statement in node.body:
            local.visit(statement)
        self.bindings = {**previous, **local.values}
        for parameter in node.type_params:
            self.visit(parameter)
        for statement in node.body:
            self.visit(statement)
        self.symbols.pop()
        self.bindings = previous

    @override
    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        owner = ".".join(self.symbols)
        self.symbols.append(node.name)
        for expression in [*node.decorator_list, *node.args.defaults, *[each for each in node.args.kw_defaults if each]]:
            self.visit(expression)
        for argument in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs, node.args.vararg, node.args.kwarg]:
            if argument and argument.annotation:
                self.visit(argument.annotation)
        if node.returns:
            self.visit(node.returns)
        for parameter in node.type_params:
            self.visit(parameter)
        previous = self.bindings
        local = Bindings(self.module, self.aliases)
        for argument in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs, node.args.vararg, node.args.kwarg]:
            if argument:
                annotation = reference(argument.annotation, self.module, self.aliases) if argument.annotation else None
                if argument.arg == "self" and owner:
                    annotation = f"{self.module}.{owner}"
                local.bind(argument.arg, annotation)
        for statement in node.body:
            local.visit(statement)
        self.bindings = {**self.class_scopes.get(owner, previous), **local.values}
        for statement in node.body:
            self.visit(statement)
        self.symbols.pop()
        self.bindings = previous

    @override
    def visit_AsyncFunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.visit_FunctionDef(node)

    @override
    def visit_Lambda(self, node: ast.Lambda) -> None:
        for default in [*node.args.defaults, *[each for each in node.args.kw_defaults if each]]:
            self.visit(default)
        previous = self.bindings
        arguments = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs, node.args.vararg, node.args.kwarg]
        self.bindings = {**previous, **{arg.arg: None for arg in arguments if arg}}
        self.visit(node.body)
        self.bindings = previous

    @override
    def visit_ListComp(self, node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp) -> None:
        previous = self.bindings
        self.bindings = previous.copy()
        for generator in node.generators:
            self.visit(generator.iter)
            for target in ast.walk(generator.target):
                if isinstance(target, ast.Name):
                    self.bindings[target.id] = None
            for condition in generator.ifs:
                self.visit(condition)
        if isinstance(node, ast.DictComp):
            self.visit(node.key)
            if node.value is not None:
                self.visit(node.value)
        else:
            self.visit(node.elt)
        self.bindings = previous

    @override
    def visit_SetComp(self, node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp) -> None:
        self.visit_ListComp(node)

    @override
    def visit_DictComp(self, node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp) -> None:
        self.visit_ListComp(node)

    @override
    def visit_GeneratorExp(self, node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp) -> None:
        self.visit_ListComp(node)


@lru_cache(maxsize=1)
def _index(corpus: Corpus) -> Index:
    return Index(corpus.files)


def enum_value_access(*, codecs: tuple[str, ...] = ()) -> Callable[[Source], Iterable[Hit]]:
    """A finder for `<expr>.value` where the expression is an enum or cannot be proven to be a plain class with a `value` field.

    `codecs` are fnmatch globs of the repo-relative files allowed to spell it (the modules that encode and decode the enum). The key
    is `path|enclosing symbol|receiver|occurrence`, not the line, so an edit above a site does not move its row. The analysis is
    static and never imports the code; the enum classes are found over every file the rule scans.
    """

    def find(source: Source) -> Iterable[Hit]:
        if any(fnmatch(source.rel, pattern) for pattern in codecs):
            return
        scanner = Scanner(_index(source.corpus), source.rel)
        scanner.visit(scanner.tree)
        yield from scanner.sites.items()

    return find
