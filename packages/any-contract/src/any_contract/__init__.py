from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_contract.surface import Drift, check_surface, surface_of

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

__all__ = ["Drift", "Violation", "check_contract", "check_surface", "diff_schema", "surface_of", "undeclared"]

_SHOWN = 300

type _Facet = tuple[tuple[object, ...], tuple[object, ...]]


@dataclass(frozen=True)
class Violation:
    text: str


def check_contract(
    local_number: int,
    remote: object,
    *,
    key: str = "contract",
    capabilities: Iterable[str] = (),
    capabilities_key: str = "capabilities",
) -> Violation | None:
    doc: object = remote
    if isinstance(remote, str | bytes):
        try:
            doc = json.loads(remote)
        except ValueError:
            return Violation(f"not JSON, so not contract {local_number}: {_excerpt(remote)}")
    if not isinstance(doc, dict):
        return Violation(f"not an object, so not contract {local_number}: {_excerpt(doc)}")
    if doc.get(key) != local_number:
        return Violation(f"an answer that is not contract {local_number} ({key}={doc.get(key)!r}): {_excerpt(doc)}")
    have = doc.get(capabilities_key, [])
    names = {have} if isinstance(have, str) else set(have) if isinstance(have, list) else set()
    missing = sorted(set(capabilities) - names)
    if missing:
        return Violation(f"contract {local_number} without capability {', '.join(missing)}")
    return None


def _excerpt(value: object) -> str:
    return f"{value!r:.{_SHOWN}}"


def _node(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _names(value: object) -> set[str]:
    return {n for n in _list(value) if isinstance(n, str)}


def diff_schema(want: Mapping[str, object], have: Mapping[str, object], path: str = "") -> dict[str, _Facet]:
    out: dict[str, _Facet] = {}
    wanted = set(_node(want.get("properties"))) | _names(want.get("required"))
    actual = set(_node(have.get("properties"))) | _names(have.get("required"))
    for facet, left, right in (
        ("fields", wanted, actual),
        ("enum", set(_list(want.get("enum"))), set(_list(have.get("enum")))),
    ):
        if left != right:
            out[f"{path}.{facet}"] = (tuple(sorted(left - right, key=repr)), tuple(sorted(right - left, key=repr)))
    for name in wanted | actual:
        out.update(
            diff_schema(
                _node(_node(want.get("properties")).get(name)),
                _node(_node(have.get("properties")).get(name)),
                f"{path}.{name}",
            )
        )
    for key, suffix in (("items", "[]"), ("additionalProperties", "{}")):
        left, right = want.get(key), have.get(key)
        if isinstance(left, dict) or isinstance(right, dict):
            out.update(diff_schema(_node(left), _node(right), path + suffix))
    for key in ("anyOf", "oneOf"):
        left_list, right_list = _list(want.get(key)), _list(have.get(key))
        for i in range(max(len(left_list), len(right_list))):
            out.update(
                diff_schema(
                    _node(left_list[i] if i < len(left_list) else None),
                    _node(right_list[i] if i < len(right_list) else None),
                    f"{path}.{key}[{i}]",
                )
            )
    return out


def undeclared(
    found: Mapping[str, _Facet],
    known: Mapping[str, tuple[tuple[object, ...], tuple[object, ...], str]],
) -> tuple[list[str], list[str]]:
    new = sorted(p for p, v in found.items() if p not in known or known[p][:2] != v)
    resolved = sorted(p for p, v in known.items() if p not in found or found[p] != v[:2])
    return new, resolved
