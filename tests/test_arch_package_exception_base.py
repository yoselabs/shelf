from __future__ import annotations

import ast
import builtins
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from any_arch import Row, Rule, plant, rows
from any_arch.source import sources

from tests.arch_keys import DEBT_UNTIL

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from any_arch import Hit, Source

_ROOT = Path(__file__).resolve().parent.parent
_SCOPE = ("{member}/src/**/*.py",)
_BUILTIN_EXCEPTIONS = {n for n, v in vars(builtins).items() if isinstance(v, type) and issubclass(v, BaseException)}


def _bases(node: ast.ClassDef) -> list[str]:
    return [ast.unparse(base).split(".")[-1] for base in node.bases]


class _Packages:
    def __init__(self, root: Path) -> None:
        classes = [(s.package, s.rel, n) for s in sources(root, _SCOPE) for n in ast.walk(s.tree) if isinstance(n, ast.ClassDef)]
        exceptions = set(_BUILTIN_EXCEPTIONS)
        grew = True
        while grew:
            grew = False
            for _, _, node in classes:
                if node.name not in exceptions and any(base in exceptions for base in _bases(node)):
                    exceptions.add(node.name)
                    grew = True
        defined: dict[str, set[str]] = {}
        for package, _, node in classes:
            if node.name in exceptions:
                defined.setdefault(package, set()).add(node.name)
        self.roots: dict[str, list[tuple[str, int, str]]] = {}
        for package, rel, node in classes:
            if node.name in defined.get(package, set()) and not any(base in defined[package] for base in _bases(node)):
                self.roots.setdefault(package, []).append((rel, node.lineno, node.name))


def _finder(root: Path) -> Callable[[Source], Iterable[Hit]]:
    built: list[_Packages] = []

    def find(source: Source) -> Iterable[Hit]:
        if not built:
            built.append(_Packages(root))
        roots = built[0].roots.get(source.package, [])
        if len(roots) > 1:
            yield from ((source.rel.split("/src/", 1)[0], line) for rel, line, _ in roots if rel == source.rel)

    return find


_ALLOWED: dict[str, Row] = {
    **rows(
        "outcome: `DeclarationError` (root of the undeclared, ungrouped, unknown-surface and unbound-verb "
        "errors) is a build-time "
        "defect in the app's own declarations, raised before any request; none must be "
        "caught as a wire error (`except McpHttpError` handles what a caller sent, this is what the programmer wrote); "
        "`ContractError` (`verbs.contract`) is the same kind: a contract build that names a call its own API refuses, a "
        "defect in the generator's argument table, never a reply",
        ("packages/verbs", 3),
    ),
    **rows(
        "outcome: `EntrySignal` and `ParentGone` are SystemExit signals (control flow that ends the process), apart from the "
        "`AnyAgentError` root on purpose: `except AnyAgentError` must not stop a process exit",
        ("packages/any-agent", 3),
    ),
}


def _rule(root: Path, allowed: dict[str, Row]) -> Rule:
    return Rule(
        "package-exception-base",
        "a package defines exceptions with more than one root (derive them from one package base class, or add a reasoned row)",
        _finder(root),
        allowed,
        ("debt", "outcome"),
        _SCOPE,
        debt_until=DEBT_UNTIL,
    )


PACKAGE_BASE = _rule(_ROOT, _ALLOWED)


_PLANTED = "class Base(Exception): ...\n"


@pytest.mark.parametrize(
    ("source", "lines"),
    [
        ("class A(ValueError): ...\nclass B(RuntimeError): ...\n", [1, 2]),
        ("class Base(Exception): ...\nclass Other(OSError): ...\nclass Child(Base): ...\n", [1, 2]),
        ("class Base(Exception): ...\nclass Mid(Base): ...\nclass Rogue(KeyError): ...\n", [1, 3]),
        ("import x\nclass A(Exception): ...\nclass B(x.Err): ...\nclass Err(Exception): ...\n", [2, 4]),
    ],
)
def test_a_planted_second_exception_root_is_found(tmp_path: Path, source: str, lines: list[int]) -> None:
    assert plant(_rule(tmp_path, {}), tmp_path, source) == {"packages/pkg": lines}


@pytest.mark.parametrize(
    "source",
    [
        "class A(ValueError): ...\n",
        "class Base(Exception): ...\nclass A(Base): ...\nclass B(A): ...\nclass C(Base, KeyError): ...\n",
        "class Base(Exception): ...\nclass Child(Base): ...\nclass Plain: ...\nclass Mixin(object): ...\n",
        "class Plain: ...\nclass Dataclass:\n    x: int = 1\n",
    ],
)
def test_one_root_or_no_exception_is_not_a_hit(tmp_path: Path, source: str) -> None:
    assert plant(_rule(tmp_path, {}), tmp_path, source) == {}


def test_a_root_is_found_through_another_package_exception(tmp_path: Path) -> None:
    plant(_rule(tmp_path, {}), tmp_path, "class LibError(Exception): ...\n", path="packages/lib/src/lib/__init__.py")
    app = "from lib import LibError\nclass AppError(LibError): ...\nclass Other(ValueError): ...\n"
    assert plant(_rule(tmp_path, {}), tmp_path, app, path="packages/app/src/app/__init__.py") == {"packages/app": [2, 3]}
