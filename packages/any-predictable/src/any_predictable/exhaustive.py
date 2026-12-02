"""A branch on a closed set (an Enum, a Literal alias, a tagged union of dataclasses) must be exhaustive, with an AI hint.

The failure this closes: a member is added to a closed set and some branching site silently ignores it. pyrefly forces a site only
when the site is written in a form its narrowing understands (a chain or `match` whose function return type needs every arm, or
one that ends in `assert_never`). Everything else compiles clean: a dispatch table, a subset literal, an `else: raise`, a chain
that only has side effects, a `.value == "x"` that bypasses the enum. This module finds those sites with the AST.

One finder function per form, each yielding `Finding`s over one parsed file and the repo's closed sets:

| form | a hit is |
|---|---|
| `membership` | a tuple, set or list literal of 2+ members of one set (after `in`, assigned, passed, or an operand of `&`) |
| `chain` | an if/elif chain, sibling ifs or `match` testing every member (2+), ending in nothing or `raise`, not return-forced |
| `table` | a dict literal keyed by 2+ members of one set |
| `value` | `x.value == "s"` (or `in (...)`) where `"s"` is the value of a member of an Enum: the string bypasses the enum |

A chain that ends in `assert_never` is total and clean. A chain that ends in a default `else` / `case _` is out of scope (about 40% of
them are deliberate: a folded default). A chain that tests only some members is an intentional subset and is out of scope. A chain
the return type forces (its function returns a value, the chain is the last statement, every arm returns) is pyrefly's to report.

Resolution is static and by name inside the scanned tree: Enum classes (members: class-level assignments), module-level
`X = Literal[...]` aliases (a subject is typed by its parameter's annotation), module-level unions `X = A | B` of
dataclasses defined in the tree. Blind spots, stated so nobody trusts it past them: a closed set that flows through a plain `str`,
a subject typed by `self.attr` or a call result, a branch split across functions, an import alias (`Verdict as V`), a name defined
in several packages resolves to the file's own package (else it is dropped as ambiguous), ternary chains.

The exemption path is any-arch's: a row keyed `path:function:Set` with a reason and a date.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_arch import Row, Rule, check
from any_arch.source import sources

from any_predictable.closed_sets import SCOPE, ClosedSet, Facts, Func, Scope, build_facts, elements, members_of, merge, scoped

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping
    from datetime import date
    from pathlib import Path

    from any_arch import Hit, Source


FIX = (
    "a branch on a closed set (Enum, Literal, tagged union) that pyrefly does not force to be exhaustive: adding a member leaves it "
    "silently wrong. Make the branch total (`match` with `case _: assert_never(v)`, or end the chain with `else: assert_never(v)`); "
    "key a table by the set and test that its keys equal the members; if it is deliberate, add a row with a reason and a date."
)


@dataclass(frozen=True)
class Finding:
    """One site that branches on `set_name` in a way pyrefly does not force; `hint` is what the AI should do about it."""

    form: str
    rel: str
    line: int
    qual: str
    set_name: str
    members: tuple[str, ...]
    tested: tuple[str, ...]
    hint: str

    @property
    def key(self) -> str:
        """The row key: file, function, set. One site that branches twice on one set is one row with a count."""
        return f"{self.rel}:{self.qual}:{self.set_name}"


def _finding(source: Source, node: ast.AST, scope: Scope, closed: ClosedSet, tested: Iterable[str], *, form: str, hint: str) -> Finding:
    site = f"{source.rel}:{scope.qual}"
    members = ", ".join(closed.members)
    order = tuple(m for m in closed.members if m in set(tested))
    return Finding(
        form,
        source.rel,
        getattr(node, "lineno", 1),
        scope.qual,
        closed.name,
        closed.members,
        order,
        hint.format(site=site, set=closed.name, members=members, tested=", ".join(order)),
    )


_MEMBERSHIP_HINT = (
    "{site}: this literal lists {tested} of {set} (members: {members}) by hand, so a new member is silently outside it. Put the fact on "
    "the member (a field or method of {set}) or pin the list with a test that fails when members change; if the subset is deliberate, "
    "say why in an exemption with a reason and a date."
)
_CHAIN_HINT = (
    "{site}: this branch tests every member of {set} (members: {members}) and ends {ending}, so adding a member is not a type error here. "
    "Make it total: use match with case _: assert_never(v), or end the chain with else: assert_never(v), so adding a member becomes "
    "a type error here. If the default is deliberate, say why in an exemption with a reason and a date."
)
_TABLE_HINT = (
    "{site}: this table is keyed by {tested} of {set} (members: {members}). Key the table by the enum and add a test or a check that "
    "its keys equal the set of members; if it is deliberately partial, say why in an exemption with a reason and a date."
)
_VALUE_HINT = (
    "{site}: this compares .value with a string that is a member value of {set} (members: {members}), which bypasses the enum, so a "
    "rename or a new member goes unseen. Compare with the member itself ({set}.{tested}), or convert once with {set}(text) and branch "
    "on the member."
)


# --- form 1: subset literals and sets -------------------------------------------------------------------------------


def membership(source: Source, facts: Facts) -> Iterator[Finding]:
    """A tuple, set or list literal naming 2+ members of one set: after `in`, assigned, passed, or operand of `&`."""
    typed_by: dict[int, ast.expr] = {}
    nodes = scoped(source.tree, facts)
    for node, _ in nodes:
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.In | ast.NotIn):
            typed_by[id(node.comparators[0])] = node.left
    for node, scope in nodes:
        if not isinstance(node, ast.Tuple | ast.Set | ast.List):
            continue
        tested: dict[str, set[str]] = {}
        for element in node.elts:
            merge(tested, members_of(element, facts, scope, typed_by.get(id(node))))
        for name, members in tested.items():
            if len(members) >= 2:
                yield _finding(source, node, scope, facts.sets[name], members, form="membership", hint=_MEMBERSHIP_HINT)


# --- form 2: complete chains, sibling ifs, match -------------------------------------------------------------------


def _arm(test: ast.expr, facts: Facts, scope: Scope) -> tuple[str, dict[str, set[str]]] | None:
    """(subject text, the members it is tested against) for `x is M`, `x == M`, `isinstance(x, C)`, joined by `or`; else None."""
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or):
        arms = [_arm(v, facts, scope) for v in test.values]
        if any(a is None for a in arms) or len({a[0] for a in arms if a}) != 1:
            return None
        merged: dict[str, set[str]] = {}
        for arm in arms:
            if arm:
                merge(merged, arm[1])
        return next(a[0] for a in arms if a), merged
    if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Is | ast.Eq):
        left, right = test.left, test.comparators[0]
        for subject, other in ((left, right), (right, left)):
            if (members := members_of(other, facts, scope, subject)) and not members_of(subject, facts):
                return ast.unparse(subject), members
        return None
    if isinstance(test, ast.Call) and ast.unparse(test.func) == "isinstance" and len(test.args) == 2:
        kinds = test.args[1].elts if isinstance(test.args[1], ast.Tuple) else [test.args[1]]
        merged = {}
        for kind in kinds:
            merge(merged, members_of(kind, facts))
        return (ast.unparse(test.args[0]), merged) if merged else None
    return None


def _is_assert_never(stmt: ast.stmt) -> bool:
    value = stmt.value if isinstance(stmt, ast.Expr | ast.Return) else None
    return isinstance(value, ast.Call) and ast.unparse(value.func).split(".")[-1] == "assert_never"


def _ending(body: list[ast.stmt]) -> str:
    """How a default branch ends: assert_never (total), raise, or something else (a deliberate default)."""
    if any(_is_assert_never(s) for s in body):
        return "assert_never"
    return "raise" if body and isinstance(body[-1], ast.Raise) else "default"


def _terminates(body: list[ast.stmt]) -> bool:
    return bool(body) and isinstance(body[-1], ast.Return | ast.Raise)


def _returns_a_value(func: Func | None) -> bool:
    """The function declares a return type that is not None, so a missing return is a type error pyrefly reports."""
    if func is None or func.returns is None:
        return False
    return ast.unparse(func.returns) not in {"None", "NoReturn", "Never"}


def _forced_by_return(scope: Scope, owner: list[ast.stmt], last: ast.stmt, arms: list[list[ast.stmt]]) -> bool:
    """pyrefly reports a missing arm when the chain is the last statement of a value-returning function and every arm returns."""
    return (
        _returns_a_value(scope.func)
        and scope.func is not None
        and owner is scope.func.body
        and owner[-1] is last
        and all(_terminates(a) for a in arms)
    )


def _chain_of(stmt: ast.If) -> tuple[list[tuple[ast.expr, list[ast.stmt]]], list[ast.stmt] | None]:
    """The (test, body) arms of an if/elif chain and its final else body (None: no else)."""
    arms: list[tuple[ast.expr, list[ast.stmt]]] = []
    node: ast.If = stmt
    while True:
        arms.append((node.test, node.body))
        if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
            node = node.orelse[0]
            continue
        return arms, (node.orelse or None)


def _blocks(tree: ast.Module) -> Iterator[list[ast.stmt]]:
    for node in ast.walk(tree):
        for name in ("body", "orelse", "finalbody"):
            block = getattr(node, name, None)
            if isinstance(block, list) and block and isinstance(block[0], ast.stmt):
                yield block


def _elifs(tree: ast.Module) -> set[int]:
    """The ids of the `If` nodes that are the `elif` of another."""
    return {id(n.orelse[0]) for n in ast.walk(tree) if isinstance(n, ast.If) and len(n.orelse) == 1 and isinstance(n.orelse[0], ast.If)}


@dataclass(frozen=True)
class Run:
    """One chain, run of sibling ifs, or `match`: its statements, the members it tests per set, its arm bodies, how it ends."""

    stmts: list[ast.stmt]
    tested: dict[str, set[str]]
    bodies: list[list[ast.stmt]]
    ending: str  # none, raise, assert_never or default


def _runs(block: list[ast.stmt], facts: Facts, scope: Scope, elifs: set[int]) -> Iterator[Run]:
    """Each if/elif chain, or run of sibling ifs on one subject, in one block."""
    i = 0
    while i < len(block):
        stmt = block[i]
        if not isinstance(stmt, ast.If) or id(stmt) in elifs:
            i += 1
            continue
        subject: str | None = None
        tested: dict[str, set[str]] = {}
        bodies: list[list[ast.stmt]] = []
        taken: list[ast.stmt] = []
        ending = "none"
        j = i
        while j < len(block) and isinstance(node := block[j], ast.If):
            arms, tail = _chain_of(node)
            parsed = [_arm(test, facts, scope) for test, _ in arms]
            subjects = {p[0] for p in parsed if p}
            if any(p is None for p in parsed) or len(subjects) != 1 or (subject is not None and subject not in subjects):
                break
            subject = next(iter(subjects))
            for p in parsed:
                if p:
                    merge(tested, p[1])
            bodies += [body for _, body in arms]
            taken.append(node)
            j += 1
            if tail is not None:
                ending = _ending(tail)
                bodies.append(tail)
                break
        if taken:
            if ending == "none" and j < len(block):  # sibling ifs closed by a statement after them
                after = block[j]
                if _is_assert_never(after):
                    ending = "assert_never"
                elif isinstance(after, ast.Raise):
                    ending = "raise"
            yield Run(taken, tested, bodies, ending)
        i = max(j, i + 1)


def _match_run(facts: Facts, scope: Scope, node: ast.Match) -> Run:
    tested: dict[str, set[str]] = {}
    ending = "none"
    for case in node.cases:
        patterns = case.pattern.patterns if isinstance(case.pattern, ast.MatchOr) else [case.pattern]
        for pattern in patterns:
            if isinstance(pattern, ast.MatchAs) and pattern.pattern is None:  # `case _:` or a bare capture
                ending = _ending(case.body)
            elif case.guard is None and isinstance(pattern, ast.MatchValue):
                merge(tested, members_of(pattern.value, facts, scope, node.subject))
            elif case.guard is None and isinstance(pattern, ast.MatchClass):
                merge(tested, members_of(pattern.cls, facts))
    return Run([node], tested, [case.body for case in node.cases], ending)


def _run_findings(source: Source, facts: Facts, scope: Scope, run: Run, block: list[ast.stmt]) -> Iterator[Finding]:
    if run.ending in {"assert_never", "default"}:
        return
    for name, members in run.tested.items():
        closed = facts.sets[name]
        if len(members) < 2 or set(closed.members) != members:
            continue
        if run.ending == "none" and _forced_by_return(scope, block, run.stmts[-1], [b for b in run.bodies if b]):
            continue
        how = "in a raise" if run.ending == "raise" else "with no else"
        yield _finding(source, run.stmts[0], scope, closed, members, form="chain", hint=_CHAIN_HINT.replace("{ending}", how))


def chains(source: Source, facts: Facts) -> Iterator[Finding]:
    """A complete if/elif chain, sibling ifs or `match` over one set, ending in nothing or `raise`, not forced by the return type."""
    scopes = {id(node): scope for node, scope in scoped(source.tree, facts)}
    elifs = _elifs(source.tree)
    for block in _blocks(source.tree):
        owner = scopes.get(id(block[0]), Scope("<module>", None, {}))
        for run in _runs(block, facts, owner, elifs):
            yield from _run_findings(source, facts, owner, run, block)
        for stmt in block:
            if isinstance(stmt, ast.Match):
                scope = scopes.get(id(stmt), owner)
                yield from _run_findings(source, facts, scope, _match_run(facts, scope, stmt), block)


# --- form 3: dict dispatch tables --------------------------------------------------------------------------------------


def tables(source: Source, facts: Facts) -> Iterator[Finding]:
    """A dict literal keyed by 2+ members of one Enum or union."""
    for node, scope in scoped(source.tree, facts):
        if not isinstance(node, ast.Dict):
            continue
        tested: dict[str, set[str]] = {}
        for key in node.keys:
            if key is not None:
                merge(tested, members_of(key, facts))
        for name, members in tested.items():
            if len(members) >= 2:
                yield _finding(source, node, scope, facts.sets[name], members, form="table", hint=_TABLE_HINT)


# --- form 4: .value compared with a member's string -----------------------------------------------------------------


def values(source: Source, facts: Facts) -> Iterator[Finding]:
    """`x.value == "s"` or `x.value in ("s", ...)` where "s" is the string value of an Enum member."""
    for node, scope in scoped(source.tree, facts):
        if not (
            isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.left, ast.Attribute) and node.left.attr == "value"
        ):
            continue
        other = node.comparators[0]
        texts = elements(other) if isinstance(node.ops[0], ast.In) else [other]
        for text in texts or []:
            if isinstance(text, ast.Constant) and isinstance(text.value, str):
                for name in facts.enum_values.get(text.value, ()):
                    closed = facts.sets[name]
                    member = next(m for m, v in closed.values.items() if v == text.value)
                    yield _finding(source, node, scope, closed, [member], form="value", hint=_VALUE_HINT)


FINDERS = (membership, chains, tables, values)


# --- the rule ------------------------------------------------------------------------------------------------------


def scan(root: Path, scope: tuple[str, ...] = SCOPE) -> list[Finding]:
    """Every finding over `root`, in file and line order."""
    facts = build_facts(root, scope)
    found = [f for source in sources(root, scope) for finder in FINDERS for f in finder(source, facts.view(source.package))]
    return sorted(found, key=lambda f: (f.rel, f.line, f.set_name))


def exhaustive_rule(
    root: Path,
    table: Mapping[str, Row] | None = None,
    kinds: tuple[str, ...] = (),
    debt_until: date | None = None,
    scope: tuple[str, ...] = SCOPE,
) -> Rule:
    """The any-arch `Rule` for `root`: keys are `path:function:Set`; the closed sets are read from the tree lazily, on the first file."""
    cache: dict[str, Facts] = {}

    def find(source: Source) -> Iterator[Hit]:
        if "facts" not in cache:
            cache["facts"] = build_facts(root, scope)
        for finder in FINDERS:
            for finding in finder(source, cache["facts"].view(source.package)):
                yield finding.key, finding.line

    return Rule("exhaustive-branches", FIX, find, dict(table or {}), kinds, scope, debt_until)


def check_exhaustive(
    root: Path,
    table: Mapping[str, Row] | None = None,
    kinds: tuple[str, ...] = (),
    debt_until: date | None = None,
    today: date | None = None,
) -> None:
    """`any_arch.check` on the rule, and on failure the hint of every finding that has no row, one per site."""
    rule = exhaustive_rule(root, table, kinds, debt_until)
    try:
        check(rule, root, today)
    except AssertionError as failure:
        unlisted = [f for f in scan(root) if f.key not in rule.rows]
        hints = "\n".join(f"- {f.hint}" for f in unlisted)
        raise AssertionError(f"{failure}\nhints:\n{hints}" if hints else str(failure)) from None
