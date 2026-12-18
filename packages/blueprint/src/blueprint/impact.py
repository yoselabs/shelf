"""Conservative release consequences, without resolving or editing a consumer."""

from __future__ import annotations

import re
import tomllib
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from hashlib import sha256
from typing import TYPE_CHECKING, Literal
from urllib.parse import urlsplit

from blueprint import shelf_sources
from blueprint.migration import Entry
from blueprint.names import canonical_name
from blueprint.release_inventory import strings, table
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from collections.abc import Sequence

    from blueprint.release_inventory import Inventory, Package

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*")
_EXTRAS = re.compile(r"\[([^]]*)\]")


@dataclass(frozen=True)
class Change:
    """A scoped dependency consequence or reviewed tool delta."""

    package: str
    scope: str
    direct: bool
    before: str | None
    after: str | None
    reason: str
    kind: Literal["runtime", "tool"] = "runtime"
    blocked: bool = False


@dataclass(frozen=True)
class Impact:
    """Complete known consequences and explicit reasons certainty was withheld."""

    changes: tuple[Change, ...]
    reasons: tuple[str, ...]

    @property
    def certain(self) -> bool:
        return not self.reasons

    def to_entries(self, project: str) -> tuple[Entry, ...]:
        return tuple(
            Entry(
                id=f"{project}/impact/{index}/{row.kind}/{row.scope}/{row.package}",
                project=project,
                kind=row.kind,
                file="" if row.kind == "tool" else uv_tool.LOCK,
                selector=f"{row.scope}:{row.package}",
                before=row.before,
                after=row.after,
                reason=row.reason,
                requires_approval=row.kind == "tool" and not row.blocked,
                decision_id=f"{project}/tool/{row.package}" if row.kind == "tool" else f"{project}/shelf-snapshot",
                status="blocked" if row.blocked else "ready" if row.kind == "tool" else "informational",
            )
            for index, row in enumerate(self.changes)
        )


@dataclass(frozen=True)
class _Edge:
    name: str
    extras: tuple[str, ...] = ()
    conditional: bool = field(default=False, kw_only=True)
    origin: Literal["lock", "root", "target"] = field(default="root", kw_only=True)

    @classmethod
    def from_requirement(cls, requirement: str) -> _Edge:
        """Extract name, extras and marker presence, not validate PEP 508 versions or URLs.

        Resolution belongs to uv; impact traces the held lock conservatively even
        when a constraint is invalid or unsatisfiable.
        """
        match = _NAME.match(requirement.strip())
        if match is None:
            msg = f"unparsable requirement: {requirement}"
            raise ValueError(msg)
        extras = _EXTRAS.search(requirement.split(";", maxsplit=1)[0])
        selected = tuple(sorted(canonical_name(item.strip()) for item in extras[1].split(","))) if extras else ()
        return cls(canonical_name(match.group()), selected, conditional=";" in requirement)


def _edges(value: object) -> tuple[_Edge, ...]:
    if not isinstance(value, list):
        msg = "expected lock dependency array"
        raise TypeError(msg)
    edges: list[_Edge] = []
    for index, item in enumerate(value):
        edge = table(item)
        name = edge.get("name")
        if "name" not in edge:
            msg = f"lock dependency entry {index}: missing name"
            raise ValueError(msg)
        if not isinstance(name, str):
            msg = f"lock dependency entry {index}: name must be a string"
            raise TypeError(msg)
        extras = tuple(sorted(canonical_name(extra) for extra in strings(edge.get("extra", []))))
        edges.append(_Edge(canonical_name(name), extras, conditional="marker" in edge, origin="lock"))
    return tuple(sorted(edges, key=lambda edge: (edge.name, edge.extras, edge.conditional)))


def _lock(text: str) -> dict[str, tuple[dict[str, object], ...]]:
    data = tomllib.loads(text)
    packages = data.get("package", [])
    if not isinstance(packages, list):
        msg = "expected lock package array"
        raise TypeError(msg)
    nodes: dict[str, tuple[dict[str, object], ...]] = {}
    for index, item in enumerate(packages):
        node = table(item)
        identity = f"lock package entry {index} ({node.get('name', '<unnamed>')})"
        for key in ("name", "version"):
            if key not in node:
                msg = f"{identity}: missing {key}"
                raise ValueError(msg)
            if not isinstance(node[key], str):
                msg = f"{identity}: {key} must be a string"
                raise TypeError(msg)
        name = canonical_name(str(node["name"]))
        table(node.get("source", {}))
        nodes[name] = (*nodes.get(name, ()), node)
    return nodes


def _shelf_repository(source: dict[str, object]) -> bool:
    raw = str(source.get("git", "")).lower().removeprefix("git+")
    raw = re.sub(r"^[^/@]+@([^/:]+):", r"ssh://\1/", raw)
    parsed = urlsplit(raw)
    host = (parsed.hostname or "").removeprefix("www.")
    path = parsed.path.rstrip("/").removesuffix(".git").strip("/")
    return (host, path) == shelf_sources.host_and_repository()


def _shelf_git(source: dict[str, object]) -> bool:
    return set(source) == {"git"} and _shelf_repository(source)


def _normalized(mapping: Mapping[str, str] | tuple[tuple[str, str], ...] | None) -> dict[str, str]:
    normalized: dict[str, str] = {}
    originals: dict[str, str] = {}
    pairs = mapping.items() if isinstance(mapping, Mapping) else mapping or ()
    for name, value in sorted(pairs):
        key = canonical_name(name)
        if key in originals:
            msg = f"{originals[key]!r} and {name!r} normalize to the same name {key!r}"
            raise ValueError(msg)
        originals[key] = name
        normalized[key] = value
    return normalized


@dataclass(frozen=True)
class _Closure:
    shelf: bool
    missing: tuple[str, ...]
    absent: tuple[tuple[str, tuple[str, ...], str], ...]


@dataclass(frozen=True)
class _LockBranch:
    edges: tuple[_Edge, ...]
    absent: tuple[str, ...]


@dataclass
class _Traversal:
    nodes: dict[str, tuple[dict[str, object], ...]]
    packages: dict[str, Package]
    renamed: dict[str, str]
    removed: set[str]
    held_digests: Mapping[str, str]
    changes: list[Change] = field(default_factory=list)
    reasons: set[str] = field(default_factory=set)
    pending: list[tuple[_Edge, str, bool]] = field(default_factory=list)
    visited: set[tuple[str, str, tuple[str, ...]]] = field(default_factory=set)
    compared: set[tuple[str, str]] = field(default_factory=set)
    noted: set[tuple[str, str, str]] = field(default_factory=set)

    # Metadata diagnostics belong to a scope; reuse each (name, extras) closure within it.
    closures: dict[str, dict[tuple[str, tuple[str, ...]], _Closure]] = field(default_factory=dict)

    def block(self, name: str, scope: str, reason: str, *, direct: bool, before: str | None = None) -> None:
        key = f"{scope}:{name}: {reason}"
        if key in self.reasons:
            return
        self.reasons.add(key)
        self.changes.append(Change(name, scope, direct, before, None, reason, blocked=True))

    def is_shelf(self, name: str) -> bool:
        if name in self.packages or name in self.renamed or name in self.removed:
            return True
        return any(_shelf_repository(table(node.get("source", {}))) for node in self.nodes.get(name, ()))

    def package(self, name: str) -> Package | None:
        return self.packages.get(name) or self.packages.get(self.renamed.get(name, name))

    def compare(self, name: str, node: dict[str, object], scope: str, *, direct: bool) -> None:
        if (name, scope) in self.compared:
            return
        self.compared.add((name, scope))
        if not self.is_shelf(name):
            return
        source = table(node.get("source", {}))
        if not _shelf_git(source):
            self.block(name, scope, "shelf package locked through an unsupported source", direct=direct)
            return
        package = self.package(name)
        if package is None:
            self.block(name, scope, "package absent from target inventory", direct=direct)
            return
        before = str(node["version"])
        if name in self.renamed and name not in self.packages:
            self.changes.append(
                Change(
                    name,
                    scope,
                    direct,
                    f"{name}=={before}",
                    f"{package.name}=={package.version}",
                    f"{name} renamed to {package.name}",
                )
            )
            return
        self.compare_content(package, before, scope, direct=direct)

    def compare_content(self, package: Package, before: str, scope: str, *, direct: bool) -> None:
        name = package.name
        held_digest = self.held_digests.get(name)
        if before != package.version:
            self.changes.append(Change(name, scope, direct, before, package.version, "version changed"))
        elif not held_digest or not package.content_digest:
            self.reasons.add(f"{scope}:{name}: revision unknown")
            self.changes.append(Change(name, scope, direct, before, package.version, "revision unknown", blocked=True))
        elif held_digest != package.content_digest:
            self.changes.append(Change(name, scope, direct, before, package.version, "content changed"))

    def lock_edges(self, node: dict[str, object], extras: tuple[str, ...], scope: str) -> _LockBranch:
        absent: tuple[str, ...] = ()
        name = canonical_name(str(node["name"]))
        edges = list(self.group_edges(name, node.get("dependencies", []), scope))
        try:
            optional = {canonical_name(group): items for group, items in table(node.get("optional-dependencies", {})).items()}
            absent = tuple(extra for extra in extras if extra not in optional)
            for extra in extras:
                if extra in optional:
                    edges.extend(self.group_edges(name, optional[extra], scope))
        except (ValueError, TypeError) as error:
            self.block(name, scope, f"invalid optional dependency metadata: {error}", direct=False)
        return _LockBranch(tuple(edges), absent)

    def group_edges(self, name: str, value: object, scope: str) -> tuple[_Edge, ...]:
        edges: tuple[_Edge, ...] = ()
        try:
            edges = _edges(value)
        except (ValueError, TypeError) as error:
            self.block(name, scope, f"invalid dependency metadata: {error}", direct=False)
        return edges

    def closure(self, edge: _Edge, scope: str) -> _Closure:
        cache = self.closures.setdefault(scope, {})
        identity = (edge.name, edge.extras)
        if identity in cache:
            return cache[identity]
        pending = [edge]
        visited: set[tuple[str, tuple[str, ...]]] = set()
        missing: set[str] = set()
        absent: set[tuple[str, tuple[str, ...], str]] = set()
        shelf = False
        while pending:
            current = pending.pop()
            key = (current.name, current.extras)
            if key in visited:
                continue
            visited.add(key)
            shelf = shelf or self.is_shelf(current.name)
            nodes = self.nodes.get(current.name, ())
            if not nodes:
                missing.add(current.name)
            for node in nodes:
                branch = self.lock_edges(node, current.extras, scope)
                absent.update((current.name, current.extras, extra) for extra in branch.absent)
                pending.extend(branch.edges)
        result = _Closure(shelf=shelf, missing=tuple(sorted(missing)), absent=tuple(sorted(absent)))
        cache[identity] = result
        return result

    def extra_notices(self, closure: _Closure, scope: str, *, direct: bool, root: _Edge) -> None:
        for name, extras, extra in closure.absent:
            reason = f"{name}[{extra}]: selected extra absent from lock"
            introduced = (name, extras) == (root.name, root.extras) and root.origin != "lock"
            if introduced or self.closure(_Edge(name, extras), scope).shelf:
                self.block(name, scope, reason, direct=direct and name == root.name)
            elif (name, extra, scope) not in self.noted:
                self.noted.add((name, extra, scope))
                self.changes.append(Change(name, scope, direct and name == root.name, None, None, reason))

    def expand(self, edge: _Edge, node: dict[str, object], scope: str) -> None:
        edges = list(self.lock_edges(node, edge.extras, scope).edges)
        package = self.package(edge.name)
        if package:
            requirements = list(package.dependencies)
            for group, items in package.optional:
                if canonical_name(group) in edge.extras:
                    requirements.extend(items)
            held = set(edges)
            for requirement in requirements:
                child = _Edge.from_requirement(requirement)
                if replace(child, origin="lock") not in held:
                    edges.append(replace(child, origin="target"))
        self.pending.extend((child, scope, False) for child in edges)

    def follow_conditional(self, edge: _Edge, scope: str, closure: _Closure, *, direct: bool) -> bool:
        if not edge.conditional:
            return True
        for name in closure.missing:
            self.block(name, scope, "conditional edge to a package missing from the lock", direct=direct and name == edge.name)
        if closure.shelf:
            self.block(edge.name, scope, "conditional marker reachability to shelf", direct=direct)
        return closure.shelf

    def visit(self, edge: _Edge, scope: str, *, direct: bool) -> None:
        nodes = self.nodes.get(edge.name, ())
        absent = (
            tuple((edge.name, edge.extras, extra) for node in nodes for extra in self.lock_edges(node, edge.extras, scope).absent)
            if edge.extras
            else ()
        )
        closure = self.closure(edge, scope) if edge.conditional or len(nodes) > 1 else _Closure(shelf=False, missing=(), absent=absent)
        self.extra_notices(closure, scope, direct=direct, root=edge)
        if not self.follow_conditional(edge, scope, closure, direct=direct):
            return
        key = (edge.name, scope, edge.extras)
        if key in self.visited:
            return
        self.visited.add(key)
        if not nodes:
            self.block(edge.name, scope, "missing lock entry", direct=direct)
        elif len(nodes) > 1 and closure.shelf:
            self.block(edge.name, scope, "multiple locked versions: certainty blocked", direct=direct)
        else:
            for node in nodes:
                self.compare(edge.name, node, scope, direct=direct)
                self.expand(edge, node, scope)

    def trace(self) -> None:
        while self.pending:
            edge, scope, direct = self.pending.pop(0)
            try:
                self.visit(edge, scope, direct=direct)
            except (ValueError, TypeError) as error:
                self.block(edge.name, scope, f"invalid dependency metadata: {error}", direct=direct)

    def roots(self, requirements: Sequence[str], scope: str) -> None:
        occurrences: Counter[str] = Counter()
        for requirement in sorted(requirements):
            normalized = " ".join(requirement.split())
            occurrence = occurrences[normalized]
            occurrences[normalized] += 1
            try:
                edge = _Edge.from_requirement(requirement)
            except ValueError:
                digest = sha256(normalized.encode()).hexdigest()[:16]
                identity = f"{normalized[:40]}:{digest}"
                self.block(f"requirement:{identity}:{occurrence}", scope, "unparsable requirement", direct=True, before=requirement)
            else:
                self.pending.append((edge, scope, True))


def assess_impact(
    lock_text: str,
    requirements: Sequence[str],
    target: Inventory,
    *,
    optional: Mapping[str, Sequence[str]] | None = None,
    groups: Mapping[str, Sequence[str]] | None = None,
    locked_digests: Mapping[str, str] | None = None,
    locked_tools: Mapping[str, str] | None = None,
    reviewed_tools: Mapping[str, str] | None = None,
) -> Impact:
    """Trace held and target edges, keeping optional/dev paths in separate scopes.

    Registry packages are traversed but only shelf packages are compared. Tools
    include caller-supplied locked linter versions and mise pins. Held content
    digests must come from a trusted previous inventory, not a Git revision hash.
    Consumer optional/dev groups arrive explicitly through optional/groups. A
    dependency's groups are never installed; selected extras inherit the selecting
    edge's scope. Missing selected-extra metadata blocks only for packages whose
    held closure reaches shelf or the selecting edge comes from the caller or
    target inventory; lock-recorded external-only omissions are informational. Only
    markers make edges conditional. Conditional edges block
    certainty when their lock closure reaches shelf or contains missing metadata;
    complete external conditional branches are ignored. External resolution forks
    are traversed together, blocking only if their closure reaches shelf.
    """
    traversal = _Traversal(
        {},
        {package.name: package for package in target.packages},
        _normalized(target.policy.renamed),
        {name for name, _, _ in target.policy.removed},
        _normalized(locked_digests),
    )
    for problem in target.policy.problems(set(traversal.packages)):
        traversal.block("inventory", "runtime", problem, direct=False)
    try:
        traversal.nodes = _lock(lock_text)
    except (ValueError, KeyError, TypeError) as error:
        traversal.block(uv_tool.LOCK, "runtime", f"unparsable lock: {error}", direct=False)
    traversal.roots(requirements, "runtime")
    for label, scopes in (("optional", optional or {}), ("dev", groups or {})):
        for group, items in sorted(scopes.items()):
            traversal.roots(items, f"{label}:{group}")
    traversal.trace()
    reviewed = _normalized(reviewed_tools)
    for name, before in sorted(_normalized(locked_tools).items()):
        after = reviewed.get(name)
        if not after:
            traversal.reasons.add(f"tool:{name}: unresolved reviewed target")
            traversal.changes.append(
                Change(name, "tool", direct=True, before=before, after=None, reason="unresolved reviewed target", kind="tool", blocked=True)
            )
        elif before != after:
            traversal.changes.append(
                Change(name, "tool", direct=True, before=before, after=after, reason="reviewed tool pin changed", kind="tool")
            )
    return Impact(
        tuple(sorted(traversal.changes, key=lambda row: (row.kind, row.scope, row.package, row.reason))), tuple(sorted(traversal.reasons))
    )
