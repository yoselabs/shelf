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


def membership(source: Source, facts: Facts) -> Iterator[Finding]:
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


def _arm(test: ast.expr, facts: Facts, scope: Scope) -> tuple[str, dict[str, set[str]]] | None:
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
    if any(_is_assert_never(s) for s in body):
        return "assert_never"
    return "raise" if body and isinstance(body[-1], ast.Raise) else "default"


def _terminates(body: list[ast.stmt]) -> bool:
    return bool(body) and isinstance(body[-1], ast.Return | ast.Raise)


def _returns_a_value(func: Func | None) -> bool:
    if func is None or func.returns is None:
        return False
    return ast.unparse(func.returns) not in {"None", "NoReturn", "Never"}


def _forced_by_return(scope: Scope, owner: list[ast.stmt], last: ast.stmt, arms: list[list[ast.stmt]]) -> bool:
    return (
        _returns_a_value(scope.func)
        and scope.func is not None
        and owner is scope.func.body
        and owner[-1] is last
        and all(_terminates(a) for a in arms)
    )


def _chain_of(stmt: ast.If) -> tuple[list[tuple[ast.expr, list[ast.stmt]]], list[ast.stmt] | None]:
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
    return {id(n.orelse[0]) for n in ast.walk(tree) if isinstance(n, ast.If) and len(n.orelse) == 1 and isinstance(n.orelse[0], ast.If)}


@dataclass(frozen=True)
class Run:
    stmts: list[ast.stmt]
    tested: dict[str, set[str]]
    bodies: list[list[ast.stmt]]
    ending: str


def _runs(block: list[ast.stmt], facts: Facts, scope: Scope, elifs: set[int]) -> Iterator[Run]:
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
            if ending == "none" and j < len(block):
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
            if isinstance(pattern, ast.MatchAs) and pattern.pattern is None:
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


def tables(source: Source, facts: Facts) -> Iterator[Finding]:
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


def values(source: Source, facts: Facts) -> Iterator[Finding]:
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


def scan(root: Path, scope: tuple[str, ...] = SCOPE) -> list[Finding]:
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
    rule = exhaustive_rule(root, table, kinds, debt_until)
    try:
        check(rule, root, today)
    except AssertionError as failure:
        unlisted = [f for f in scan(root) if f.key not in rule.rows]
        hints = "\n".join(f"- {f.hint}" for f in unlisted)
        raise AssertionError(f"{failure}\nhints:\n{hints}" if hints else str(failure)) from None
