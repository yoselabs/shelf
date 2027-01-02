from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint.stacks.node.design_rules.node_sources import package, tokens

if TYPE_CHECKING:
    from blueprint.comment_ban import Hit
    from blueprint.stacks.node.design_rules.node_sources import Sources

_IDENTIFIER = re.compile(r"^[A-Za-z_$][\w$]*$")
_CLIENT = "<database-client>"
_PLUMBING = "<database-plumbing>"
_CLIENT_TYPES = {
    "pg": {"Pool", "Client", "PoolClient", "Queryable"},
    "mysql2": {"Pool", "Connection", "PoolConnection", "PromisePool", "PromiseConnection"},
    "postgres": {"Sql"},
    "kysely": {"Kysely", "Transaction"},
    "@prisma/client": {"PrismaClient"},
}
_CONSTRUCTORS = {"pg": {"Pool", "Client"}, "kysely": {"Kysely"}, "@prisma/client": {"PrismaClient"}}
_FACTORIES = {"postgres": {"default"}, "mysql2": {"createPool", "createConnection"}}
_MODIFIERS = {"public", "private", "protected", "readonly", "declare", "static", "abstract", "override"}


@dataclass(frozen=True)
class _Origin:
    module: str
    member: str
    type_only: bool = False


@dataclass(frozen=True)
class _Binding:
    name: str
    scope: tuple[int, int]
    at: int
    value: tuple[str, ...] = ()
    annotation: tuple[str, ...] = ()
    origin: _Origin | None = None


def _split(parts: list[str]) -> list[list[str]]:
    groups: list[list[str]] = [[]]
    depth = 0
    for part in parts:
        if part == "," and depth == 0:
            groups.append([])
            continue
        groups[-1].append(part)
        if part in {"(", "{", "[", "<"}:
            depth += 1
        elif part in {")", "}", "]", ">"}:
            depth -= 1
    return groups


def _enclosing(scopes: list[tuple[int, int]], start: int, end: int, whole: tuple[int, int]) -> tuple[int, int]:
    return min(
        (scope for scope in scopes if scope[0] <= start and end <= scope[1] and scope != (start, end)),
        key=lambda scope: scope[1] - scope[0],
        default=whole,
    )


class QueryClients:
    def __init__(self, sources: Sources, path: str, text: str, plumbing: frozenset[str]) -> None:
        self.sources = sources
        self.whole = (0, len(text.encode("utf-8")))
        facts = [hit for hit in sources.facts if hit.path == path]
        self.ranges: dict[str, list[tuple[int, int]]] = {
            name: [(hit.start, hit.end) for hit in facts if hit.rule.removesuffix("-tsx") == f"node-design-{name}"]
            for name in ("scope", "class", "method")
        }
        self.ranges["dynamic-this"] = list[tuple[int, int]]()
        self.bindings: list[_Binding] = []
        self.written: set[str] = set()
        self.uncertain = "var" in tokens(text)
        for hit in facts:
            self._fact(hit, plumbing)

    def _fact(self, hit: Hit, plumbing: frozenset[str]) -> None:
        kind = hit.rule.removesuffix("-tsx")
        parts = tokens(self.sources.text(hit))
        if not parts:
            return
        if kind == "node-design-write":
            self.written.update(part for part in parts if _IDENTIFIER.fullmatch(part))
        elif kind == "node-design-binding":
            if parts[0] == "import":
                self._import_binding(parts, plumbing)
            elif parts[0] == "(":
                for parameter in _split(parts[1:-1]):
                    self._declare(parameter, hit)
            else:
                self._declare(parts, hit)
        elif kind == "node-design-scope":
            self._scope_bindings(parts, hit)
        elif kind == "node-design-method" and parts[0] == "static":
            self.ranges["dynamic-this"].append((hit.start, hit.end))

    def _scope_bindings(self, parts: list[str], hit: Hit) -> None:
        if parts[0] == "async":
            parts = parts[1:]
        if len(parts) > 1 and parts[1] == "=" and _IDENTIFIER.fullmatch(parts[0]):
            self.bindings.append(_Binding(parts[0], (hit.start, hit.end), hit.start))
        if parts[0] == "function":
            self.ranges["dynamic-this"].append((hit.start, hit.end))
            if len(parts) > 1 and _IDENTIFIER.fullmatch(parts[1]):
                self.bindings.append(_Binding(parts[1], self._binding_scope(hit.start, hit.end), hit.start))
        if parts[0] in {"catch", "for"}:
            closing = next((index for index, part in enumerate(parts) if part in {")", "in", "of", ";"}), len(parts))
            self.bindings.extend(
                _Binding(part, (hit.start, hit.end), hit.start) for part in parts[1:closing] if _IDENTIFIER.fullmatch(part)
            )

    def _binding_scope(self, start: int, end: int) -> tuple[int, int]:
        return _enclosing(self.ranges["scope"], start, end, self.whole)

    def _import_binding(self, parts: list[str], plumbing: frozenset[str]) -> None:
        if "from" not in parts:
            return
        at = parts.index("from")
        specifier = parts[at + 1][1:-1]
        module = _PLUMBING if specifier in plumbing else package(specifier)
        prefix = parts[1:at]
        type_only = prefix[0] == "type"
        if type_only:
            prefix = prefix[1:]
        if prefix and _IDENTIFIER.fullmatch(prefix[0]) and prefix[0] != "type":
            self.bindings.append(_Binding(prefix[0], self.whole, -1, origin=_Origin(module, "default", type_only)))
        if "*" in prefix and "as" in prefix:
            self.bindings.append(_Binding(prefix[prefix.index("as") + 1], self.whole, -1, origin=_Origin(module, "*", type_only)))
        if "{" in prefix:
            for group in _split(prefix[prefix.index("{") + 1 : prefix.index("}")]):
                if not group:
                    continue
                inline_type = group[0] == "type" and len(group) > 1 and group[1] != "as"
                imported = group[1:] if inline_type else group
                name = imported[-1] if "as" in imported else imported[0]
                self.bindings.append(_Binding(name, self.whole, -1, origin=_Origin(module, imported[0], type_only or inline_type)))

    def _declare(self, parts: list[str], hit: Hit) -> None:
        if parts[-1:] == [";"]:
            parts = parts[:-1]
        if not parts:
            return
        if parts[0] in {"class", "type", "interface", "enum"} and len(parts) > 1:
            self.bindings.append(_Binding(parts[1], self._binding_scope(hit.start, hit.end), hit.start))
            return
        property_parameter = bool({"private", "public", "protected"}.intersection(parts[:2]))
        static = "static" in parts[:2]
        while parts and parts[0] in _MODIFIERS:
            parts = parts[1:]
        scope = self._binding_scope(hit.start, hit.end)
        field = scope in self.ranges["class"]
        name = parts[0]
        if not _IDENTIFIER.fullmatch(name):
            for part in parts:
                if _IDENTIFIER.fullmatch(part):
                    self.bindings.append(_Binding(part, scope, hit.start))
            return
        equals = parts.index("=") if "=" in parts else len(parts)
        colon = parts.index(":") if ":" in parts[:equals] else equals
        annotation = tuple(parts[colon + 1 : equals]) if colon < equals else ()
        value = tuple(parts[equals + 1 :])
        if static:
            value, annotation = (), ()
        self.bindings.append(_Binding(f"this.{name}" if field else name, scope, hit.start, value, annotation))
        if property_parameter and not field:
            owner = _enclosing(self.ranges["class"], hit.start, hit.end, self.whole)
            self.bindings.append(_Binding(f"this.{name}", owner, hit.start, value, annotation))

    def _reference(self, parts: tuple[str, ...], at: int, seen: frozenset[str]) -> _Origin | None:
        if (
            not parts
            or len(parts) % 2 == 0
            or any(not _IDENTIFIER.fullmatch(part) for part in parts[::2])
            or any(part != "." for part in parts[1::2])
        ):
            return None
        name = "".join(parts[:3]) if parts[0] == "this" else parts[0]
        used = 3 if parts[0] == "this" else 1
        if name in seen or any(part in self.written for part in name.split(".")):
            return None
        binding = self._lookup(name, at)
        if binding is None or (parts[0] == "this" and not self._owns_this(binding, at)):
            return None
        origin = self._binding_origin(binding, at, seen | {name})
        if used == len(parts):
            return origin
        if origin is not None and len(parts) == used + 2 and origin.member in {"*", "default"}:
            return _Origin(origin.module, parts[-1], origin.type_only)
        return None

    def _lookup(self, name: str, at: int) -> _Binding | None:
        candidates = [binding for binding in self.bindings if binding.name == name and binding.scope[0] <= at < binding.scope[1]]
        if not candidates:
            return None
        size = min(binding.scope[1] - binding.scope[0] for binding in candidates)
        candidates = [binding for binding in candidates if binding.scope[1] - binding.scope[0] == size]
        return candidates[0] if len(candidates) == 1 else None

    def _owns_this(self, binding: _Binding, at: int) -> bool:
        method = _enclosing(self.ranges["method"], at, at, self.whole)
        return (
            binding.scope == _enclosing(self.ranges["class"], at, at, self.whole)
            and not any(start <= at < end for start, end in self.ranges["dynamic-this"])
            and method != self.whole
            and self._binding_scope(*method) == binding.scope
        )

    def _binding_origin(self, binding: _Binding, at: int, seen: frozenset[str]) -> _Origin | None:
        if binding.origin is not None:
            origin = binding.origin
        elif binding.annotation:
            annotated = self._reference(binding.annotation, binding.at, seen)
            origin = (
                _Origin(_CLIENT, "")
                if annotated is not None
                and (annotated.module == _PLUMBING or annotated.member in _CLIENT_TYPES.get(annotated.module, set()))
                else None
            )
        elif binding.at <= at:
            origin = self._expression_origin(binding.value, binding.at, seen)
        else:
            origin = None
        return origin

    def _expression_origin(self, parts: tuple[str, ...], at: int, seen: frozenset[str]) -> _Origin | None:
        if parts[:1] == ("await",):
            parts = parts[1:]
        construct = parts[:1] == ("new",)
        if construct:
            parts = parts[1:]
        if "(" not in parts:
            return self._reference(parts, at, seen)
        opening = parts.index("(")
        depth = 0
        for index, part in enumerate(parts[opening:], opening):
            if part == "(":
                depth += 1
            elif part == ")":
                depth -= 1
                if depth == 0 and index != len(parts) - 1:
                    return None
        if depth != 0:
            return None
        origin = self._reference(parts[:opening], at, seen)
        factories = _CONSTRUCTORS if construct else _FACTORIES
        if origin is not None and not origin.type_only and origin.member in factories.get(origin.module, set()):
            return _Origin(_CLIENT, "")
        return None

    def database_query(self, hit: Hit) -> bool:
        if self.uncertain:
            return False
        parts = tokens(self.sources.text(hit))
        depth = 0
        opening = 0
        for index, part in enumerate(parts):
            if depth == 0 and parts[index : index + 3] == [".", "query", "("]:
                opening = index + 2
                break
            if part in {"(", "[", "{"}:
                depth += 1
            elif part in {")", "]", "}"}:
                depth -= 1
        if opening == 0:
            return False
        origin = self._expression_origin(tuple(parts[: opening - 2]), hit.start, frozenset())
        return (
            origin is not None
            and not origin.type_only
            and (origin.module == _CLIENT or (origin.module == _PLUMBING and origin.member != "*"))
        )
