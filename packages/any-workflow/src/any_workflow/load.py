"""Read a workflow file: every key known, every reference resolved, or a :class:`WorkflowError` naming the key."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

import any_yaml
from content_digest import digest_text

from any_workflow.model import Defaults, Node, Retry, Workflow, WorkflowError, fail

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["load"]

SCHEMA = "factory.workflow/2"
_KINDS = MappingProxyType(
    {
        "agent": frozenset({"prompt", "skill"}),
        "tool": frozenset({"shell", "python"}),
        "gate": frozenset({"shell", "python"}),
        "ask": frozenset({""}),
    }
)
_TOP = frozenset({"schema", "name", "version", "defaults", "requires", "nodes"})
_DEFAULTS = frozenset({"model", "budget_usd", "timeout_s", "max_attempts"})
_NODE = frozenset(
    {
        "id", "kind", "exec", "depends_on", "argv", "call", "skill", "prompt", "role", "model", "when", "foreach", "out",
        "timeout_s", "final", "retry",
    }
)  # fmt: skip
_RETRY = frozenset({"max", "goto", "feedback", "stop_if_same"})
_NEEDS = MappingProxyType({"shell": "argv", "python": "call", "skill": "skill", "prompt": "prompt"})
_FEEDBACK = frozenset({"capped", "full", "none"})


def load(text: str) -> Workflow:
    """Parse and validate ``text``; the digest is of the text exactly as given."""
    try:
        raw = any_yaml.load_plain(text)
    except any_yaml.YAMLError as exc:
        message = f"not readable YAML ({exc})"
        where = "file"
        raise WorkflowError(where, message) from exc
    top = _mapping(raw, "file")
    _only(top, _TOP, "file")
    if top.get("schema") != SCHEMA:
        fail("schema", f"must be {SCHEMA!r}, got {top.get('schema')!r}")
    defaults = _defaults(_mapping(top.get("defaults", {}), "defaults"))
    nodes = tuple(_node(n, i, defaults) for i, n in enumerate(_list(top.get("nodes"), "nodes")))
    _references(nodes)
    return Workflow(
        name=_text(top, "name", "file"),
        version=_int(top, "version", "file", low=1),
        defaults=defaults,
        requires=_requires(_mapping(top.get("requires", {}), "requires")),
        nodes=nodes,
        digest=digest_text(text),
    )


def _defaults(raw: Mapping[str, object]) -> Defaults:
    _only(raw, _DEFAULTS, "defaults")
    return Defaults(
        model=_text(raw, "model", "defaults", default="tier:mid"),
        budget_usd=float(_number(raw, "budget_usd", "defaults", default=2.0)),
        timeout_s=_int(raw, "timeout_s", "defaults", low=1, default=1800),
        max_attempts=_int(raw, "max_attempts", "defaults", low=1, default=2),
    )


def _requires(raw: Mapping[str, object]) -> tuple[tuple[str, str, str], ...]:
    _only(raw, frozenset({"tools", "skills"}), "requires")
    pins: list[tuple[str, str, str]] = []
    for group in ("tools", "skills"):
        for name, pin in _mapping(raw.get(group, {}), f"requires.{group}").items():
            if not isinstance(pin, str) or not pin.startswith("=="):
                fail(f"requires.{group}.{name}", "must be an exact pin like '==1.2.0'")
            pins.append((group, name, pin))
    return tuple(pins)


def _node(raw: object, index: int, defaults: Defaults) -> Node:
    where = f"nodes[{index}]"
    item = _mapping(raw, where)
    _only(item, _NODE, where)
    node_id = _text(item, "id", where)
    where = f"nodes.{node_id}"
    kind = _text(item, "kind", where)
    if kind not in _KINDS:
        fail(f"{where}.kind", f"must be one of {sorted(_KINDS)}, got {kind!r}")
    how = _text(item, "exec", where, default="prompt" if kind == "agent" else "")
    if how not in _KINDS[kind]:
        fail(f"{where}.exec", f"a {kind} node runs by {sorted(_KINDS[kind])}, got {how!r}")
    needs = _NEEDS.get(how, "")
    for field in frozenset({"argv", "call", "skill", "prompt"}) - {needs}:
        if field in item:
            fail(f"{where}.{field}", f"not used by exec {how!r}")
    if needs and needs not in item:
        fail(f"{where}.{needs}", f"exec {how!r} needs {needs}")
    return Node(
        id=node_id,
        kind=kind,
        exec=how,
        depends_on=tuple(_text_list(item.get("depends_on", []), f"{where}.depends_on")),
        argv=tuple(_text_list(item["argv"], f"{where}.argv")) if "argv" in item else (),
        call=_call(item, where),
        skill=_text(item, "skill", where, default=""),
        prompt=_text(item, "prompt", where, default=""),
        role=_text(item, "role", where, default=""),
        model=_text(item, "model", where, default=defaults.model if kind == "agent" else ""),
        when=_text(item, "when", where, default=""),
        foreach=_text(item, "foreach", where, default=""),
        out=_text(item, "out", where, default=""),
        timeout_s=_int(item, "timeout_s", where, low=1, default=defaults.timeout_s),
        final=_bool(item, "final", where),
        retry=_retry(item["retry"], where) if "retry" in item else None,
    )


def _call(item: Mapping[str, object], where: str) -> str:
    call = _text(item, "call", where, default="")
    if call and (call.count(":") != 1 or not all(call.split(":"))):
        fail(f"{where}.call", f"must be module:function, got {call!r}")
    return call


def _retry(raw: object, where: str) -> Retry:
    where = f"{where}.retry"
    item = _mapping(raw, where)
    _only(item, _RETRY, where)
    feedback = _text(item, "feedback", where, default="capped")
    if feedback not in _FEEDBACK:
        fail(f"{where}.feedback", f"must be one of {sorted(_FEEDBACK)}, got {feedback!r}")
    return Retry(
        max=_int(item, "max", where, low=1, high=20),
        goto=_text(item, "goto", where),
        feedback=feedback,
        stop_if_same=True if "stop_if_same" not in item else _bool(item, "stop_if_same", where),
    )


def _references(nodes: tuple[Node, ...]) -> None:
    ids = [n.id for n in nodes]
    for dup in {i for i in ids if ids.count(i) > 1}:
        fail(f"nodes.{dup}", "id used more than once")
    for node in nodes:
        for dep in node.depends_on:
            if dep not in ids:
                fail(f"nodes.{node.id}.depends_on", f"unknown node {dep!r}")
        if node.foreach and node.foreach.split(".")[0] not in node.depends_on:
            fail(f"nodes.{node.id}.foreach", f"{node.foreach!r} must come from a node listed in depends_on")
        if node.retry and node.retry.goto not in ids:
            fail(f"nodes.{node.id}.retry.goto", f"unknown node {node.retry.goto!r}")


def _only(item: Mapping[str, object], allowed: frozenset[str], where: str) -> None:
    extra = sorted(set(item) - allowed)
    if extra:
        fail(where, f"unknown key {extra[0]!r}; allowed: {sorted(allowed)}")


def _mapping(value: object, where: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        fail(where, "must be a mapping")
    return value


def _list(value: object, where: str) -> list[object]:
    if not isinstance(value, list) or not value:
        fail(where, "must be a non-empty list")
    return value


def _text_list(value: object, where: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        fail(where, "must be a list of non-empty text")
    return value


def _text(item: Mapping[str, object], key: str, where: str, *, default: str | None = None) -> str:
    if key not in item:
        if default is None:
            fail(f"{where}.{key}", "required")
        return default
    value = item[key]
    if not isinstance(value, str) or (not value and default is None):
        fail(f"{where}.{key}", "must be non-empty text")
    return value


def _int(item: Mapping[str, object], key: str, where: str, *, low: int, high: int | None = None, default: int | None = None) -> int:
    if key not in item:
        if default is None:
            fail(f"{where}.{key}", "required")
        return default
    value = item[key]
    if isinstance(value, bool) or not isinstance(value, int) or value < low or (high is not None and value > high):
        fail(f"{where}.{key}", f"must be a whole number from {low}{'' if high is None else f' to {high}'}")
    return value


def _number(item: Mapping[str, object], key: str, where: str, *, default: float) -> float:
    value = item.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        fail(f"{where}.{key}", "must be a positive number")
    return float(value)


def _bool(item: Mapping[str, object], key: str, where: str) -> bool:
    value = item.get(key, False)
    if not isinstance(value, bool):
        fail(f"{where}.{key}", "must be true or false")
    return value
