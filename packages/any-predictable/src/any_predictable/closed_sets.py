"""The closed sets of a tree (Enums, Literal aliases, unions of dataclasses) and how an expression names their members."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from any_arch.source import sources

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping
    from pathlib import Path

_ENUM_BASES = frozenset({"Enum", "StrEnum", "IntEnum"})
Func = ast.FunctionDef | ast.AsyncFunctionDef
SCOPE = ("packages/*/src/**/*.py",)


@dataclass(frozen=True)
class ClosedSet:
    """A closed set found in the tree: `kind` is enum, literal or union; `values` maps an Enum member to its string value."""

    name: str
    kind: str
    members: tuple[str, ...]
    values: Mapping[str, str] = field(default_factory=dict)


# --- the closed sets of the tree -------------------------------------------------------------------------------------


def _is_dataclass(node: ast.ClassDef) -> bool:
    return any(ast.unparse(d.func if isinstance(d, ast.Call) else d).split(".")[-1] == "dataclass" for d in node.decorator_list)


def _literal_values(annotation: ast.expr) -> tuple[str, ...] | None:
    """The values of `Literal["a", "b"]` (also `typing.Literal`), else None."""
    if isinstance(annotation, ast.Subscript) and ast.unparse(annotation.value).split(".")[-1] == "Literal":
        inner = annotation.slice
        elements = inner.elts if isinstance(inner, ast.Tuple) else [inner]
        if all(isinstance(e, ast.Constant) and isinstance(e.value, str | int) for e in elements):
            return tuple(str(e.value) for e in elements if isinstance(e, ast.Constant))
    return None


def _union_names(value: ast.expr) -> list[str]:
    """The simple names of `A | B | C` and `Union[A, B]`; empty for anything else."""
    if isinstance(value, ast.BinOp) and isinstance(value.op, ast.BitOr):
        return [*_union_names(value.left), *_union_names(value.right)]
    if isinstance(value, ast.Name):
        return [value.id]
    if isinstance(value, ast.Subscript) and ast.unparse(value.value).split(".")[-1] == "Union":
        elements = value.slice.elts if isinstance(value.slice, ast.Tuple) else [value.slice]
        return [e.id for e in elements if isinstance(e, ast.Name)]
    return []


def _enum_set(node: ast.ClassDef) -> ClosedSet | None:
    if not any(ast.unparse(base).split(".")[-1] in _ENUM_BASES for base in node.bases):
        return None
    members: list[str] = []
    values: dict[str, str] = {}
    for stmt in node.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            name = stmt.targets[0].id
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
            name = stmt.target.id
        else:
            continue
        if name.startswith("_"):
            continue
        members.append(name)
        value = stmt.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            values[name] = value.value
    return ClosedSet(node.name, "enum", tuple(members), values) if len(members) >= 2 else None


def _alias(stmt: ast.stmt) -> tuple[str, ast.expr] | None:
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
        return stmt.targets[0].id, stmt.value
    if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
        return stmt.target.id, stmt.value
    if isinstance(stmt, ast.TypeAlias) and isinstance(stmt.name, ast.Name):
        return stmt.name.id, stmt.value
    return None


@dataclass(frozen=True)
class Facts:
    """The closed sets of the tree by name, which sets each dataclass belongs to, and which Enums have each string value.

    A name defined more than once in the tree (blueprint, gate-runner and any-shell-policy each have a `Verdict`) resolves to the
    definition in the package of the file being read; `view(package)` is that resolution. A name still ambiguous is dropped.
    """

    sets: Mapping[str, ClosedSet]
    unions_of: Mapping[str, tuple[str, ...]]  # class name -> the union sets it is a member of
    enum_values: Mapping[str, tuple[str, ...]]  # an Enum member's string -> the enum names that have it
    candidates: Mapping[str, list[tuple[str, ClosedSet]]] = field(
        default_factory=dict, compare=False, repr=False
    )  # name -> (package, set) definitions
    walked: dict[int, list[tuple[ast.AST, Scope]]] = field(
        default_factory=dict, compare=False, repr=False
    )  # one walk per tree, shared by the finders
    views: dict[str, Facts] = field(default_factory=dict, compare=False, repr=False)

    def view(self, package: str) -> Facts:
        """The facts as the files of one package see them."""
        if package not in self.views:
            sets: dict[str, ClosedSet] = {}
            for name, options in self.candidates.items():
                pool = [c for p, c in options if p == package] or [c for _, c in options]
                if len(pool) == 1:
                    sets[name] = pool[0]
            self.views[package] = _derived(sets, self.candidates, self.walked)
        return self.views[package]


def _derived(
    sets: dict[str, ClosedSet], candidates: Mapping[str, list[tuple[str, ClosedSet]]], walked: dict[int, list[tuple[ast.AST, Scope]]]
) -> Facts:
    unions: dict[str, list[str]] = {}
    values: dict[str, list[str]] = {}
    for closed in sets.values():
        if closed.kind == "union":
            for member in closed.members:
                unions.setdefault(member, []).append(closed.name)
        for text in closed.values.values():
            values.setdefault(text, []).append(closed.name)
    return Facts(sets, {k: tuple(v) for k, v in unions.items()}, {k: tuple(v) for k, v in values.items()}, candidates, walked)


def build_facts(root: Path, scope: tuple[str, ...] = SCOPE) -> Facts:
    """Scan the tree once for its Enums, Literal aliases and dataclass unions."""
    found: dict[str, list[tuple[str, ClosedSet]]] = {}
    classes: set[str] = set()
    pending: list[tuple[str, str, list[str]]] = []
    for source in sources(root, scope):
        for node in ast.walk(source.tree):
            if isinstance(node, ast.ClassDef):
                if (enum := _enum_set(node)) is not None:
                    found.setdefault(enum.name, []).append((source.package, enum))
                elif _is_dataclass(node):
                    classes.add(node.name)
        for stmt in source.tree.body:
            if (alias := _alias(stmt)) is None:
                continue
            name, value = alias
            if (literals := _literal_values(value)) is not None and len(literals) >= 2:
                found.setdefault(name, []).append((source.package, ClosedSet(name, "literal", literals)))
            elif len(names := _union_names(value)) >= 2 and not isinstance(value, ast.Name):
                pending.append((source.package, name, names))
    for package, name, names in pending:
        if all(n in classes for n in names):
            found.setdefault(name, []).append((package, ClosedSet(name, "union", tuple(names))))
    unique = {name: options[0][1] for name, options in found.items() if len(options) == 1}
    return _derived(unique, found, {})


# --- walking a file with the name of the function around each node --------------------------------------------------


@dataclass(frozen=True)
class Scope:
    """The function (or the module) a node sits in: its dotted name, the node, and the Literal sets its names are annotated with."""

    qual: str
    func: Func | None
    typed: Mapping[str, ClosedSet]


def _has_literals(facts: Facts) -> bool:
    return any(c.kind == "literal" for c in facts.sets.values())


def _annotated_sets(func: Func, facts: Facts) -> dict[str, ClosedSet]:
    """name -> the Literal set of its annotation, for the parameters of one function."""
    typed: dict[str, ClosedSet] = {}
    for arg in [*func.args.posonlyargs, *func.args.args, *func.args.kwonlyargs]:
        name, annotation = arg.arg, arg.annotation
        if annotation is None:
            continue
        for part in _union_names(annotation):
            closed = facts.sets.get(part)
            if closed is not None and closed.kind == "literal":
                typed[name] = closed
    return typed


def scoped(tree: ast.Module, facts: Facts) -> list[tuple[ast.AST, Scope]]:
    """Every node with its scope. Nested functions are scopes of their own. Walked once per tree."""
    if id(tree) not in facts.walked:
        facts.walked[id(tree)] = list(_walk_scoped(tree, facts))
    return facts.walked[id(tree)]


def _walk_scoped(tree: ast.Module, facts: Facts) -> Iterator[tuple[ast.AST, Scope]]:

    def visit(node: ast.AST, scope: Scope, prefix: str) -> Iterator[tuple[ast.AST, Scope]]:
        for child in ast.iter_child_nodes(node):
            inner, name = scope, prefix
            if isinstance(child, Func | ast.ClassDef):
                name = f"{prefix}.{child.name}" if prefix else child.name
                inner = (
                    Scope(name, child, _annotated_sets(child, facts) if _has_literals(facts) else {})
                    if isinstance(child, Func)
                    else Scope(name, scope.func, scope.typed)
                )
            yield child, inner
            yield from visit(child, inner, name)

    yield tree, Scope("<module>", None, {})
    yield from visit(tree, Scope("<module>", None, {}), "")


# --- reading a member out of an expression -----------------------------------------------------------------------------


def members_of(expr: ast.expr, facts: Facts, scope: Scope | None = None, typed_by: ast.expr | None = None) -> dict[str, set[str]]:
    """set name -> members the expression names: `Verdict.PASS`, a union class `Circle`, or a Literal string typed by `typed_by`."""
    if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
        closed = facts.sets.get(expr.value.id)
        if closed is not None and closed.kind == "enum" and expr.attr in closed.members:
            return {closed.name: {expr.attr}}
    if isinstance(expr, ast.Name) and expr.id in facts.unions_of:
        return {union: {expr.id} for union in facts.unions_of[expr.id]}
    if isinstance(expr, ast.Constant) and scope is not None and typed_by is not None:
        closed = scope.typed.get(ast.unparse(typed_by))
        if closed is not None and str(expr.value) in closed.members:
            return {closed.name: {str(expr.value)}}
    return {}


def merge(into: dict[str, set[str]], more: Mapping[str, set[str]]) -> None:
    for name, members in more.items():
        into.setdefault(name, set()).update(members)


def elements(expr: ast.expr) -> list[ast.expr] | None:
    """The elements of a tuple / set / list literal, or of `frozenset({..})`, `set(..)`, `tuple(..)`, `list(..)` around one."""
    if isinstance(expr, ast.Tuple | ast.Set | ast.List):
        return list(expr.elts)
    if isinstance(expr, ast.Call) and len(expr.args) == 1 and ast.unparse(expr.func) in {"frozenset", "set", "tuple", "list"}:
        return elements(expr.args[0])
    return None
