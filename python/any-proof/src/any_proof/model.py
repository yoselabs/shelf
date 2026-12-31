from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TypeGuard, assert_never

from content_digest import digest


def is_object(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def is_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _s(data: dict[str, object], key: str) -> str:
    return str(data[key])


def _opt(data: dict[str, object], key: str) -> str | None:
    value = data.get(key)
    return None if value is None else str(value)


def _strs(data: dict[str, object], key: str) -> tuple[str, ...]:
    value = data.get(key)
    return tuple(str(v) for v in value) if is_list(value) else ()


def _dicts(data: dict[str, object], key: str) -> list[dict[str, object]]:
    value = data.get(key)
    if not is_list(value):
        return []
    return [v for v in value if is_object(v)]


class Kind(StrEnum):
    test = "test"
    command = "command"
    screenshot = "screenshot"
    recording = "recording"
    look = "look"

    @property
    def runs_command(self) -> bool:
        match self:
            case Kind.test | Kind.command | Kind.screenshot | Kind.recording:
                return True
            case Kind.look:
                return False
            case _:
                assert_never(self)

    @property
    def reads_tests(self) -> bool:
        match self:
            case Kind.test:
                return True
            case Kind.command | Kind.screenshot | Kind.recording | Kind.look:
                return False
            case _:
                assert_never(self)

    @property
    def media_prefix(self) -> str | None:
        match self:
            case Kind.screenshot:
                return "image/"
            case Kind.recording:
                return "video/"
            case Kind.test | Kind.command | Kind.look:
                return None
            case _:
                assert_never(self)


class State(StrEnum):
    proven = "proven"
    failed = "failed"
    stale = "stale"
    unproven = "unproven"
    waived = "waived"
    needs_look = "needs_look"

    @property
    def carries_forward(self) -> bool:
        match self:
            case State.proven | State.needs_look:
                return True
            case State.failed | State.stale | State.unproven | State.waived:
                return False
            case _:
                assert_never(self)

    @property
    def claims_proof(self) -> bool:
        match self:
            case State.proven | State.needs_look | State.failed:
                return True
            case State.stale | State.unproven | State.waived:
                return False
            case _:
                assert_never(self)


@dataclass(frozen=True)
class Point:
    acceptance: str
    kind: Kind
    command: tuple[str, ...] = ()
    scope: tuple[str, ...] = ()
    before: bool = False
    before_may_be_absent: bool = False
    timeout: float = 120.0

    def recipe_digest(self) -> str:
        return digest([self.kind.value, list(self.command), list(self.scope), self.before, self.before_may_be_absent], length=16)


@dataclass(frozen=True)
class Artifact:
    path: str
    sha256: str
    mime: str
    role: str
    case: str | None = None
    viewport: str | None = None
    label: str = ""
    text: str | None = None

    def to_json(self) -> dict[str, object]:
        out: dict[str, object] = {"path": self.path, "sha256": self.sha256, "mime": self.mime, "role": self.role}
        if self.case is not None:
            out["case"] = self.case
        if self.viewport is not None:
            out["viewport"] = self.viewport
        out["label"] = self.label
        if self.text is not None:
            out["text"] = self.text
        return out

    @classmethod
    def from_json(cls, data: dict[str, object]) -> Artifact:
        return cls(
            _s(data, "path"),
            _s(data, "sha256"),
            _s(data, "mime"),
            _s(data, "role"),
            _opt(data, "case"),
            _opt(data, "viewport"),
            _opt(data, "label") or "",
            _opt(data, "text"),
        )


@dataclass(frozen=True)
class Item:
    id: str
    acceptance: str
    kind: Kind
    status: State
    command: tuple[str, ...]
    exit: int | None
    commit: str
    tree: str
    recipe: str
    scope: tuple[str, ...] = ()
    scope_tree: str = ""
    artifacts: tuple[Artifact, ...] = ()
    summary: str = ""
    receipt: dict[str, object] = field(default_factory=dict)
    carried: dict[str, str] | None = None

    def to_json(self) -> dict[str, object]:
        out: dict[str, object] = {
            "id": self.id,
            "acceptance": self.acceptance,
            "kind": self.kind.value,
            "status": self.status.value,
            "command": list(self.command),
            "exit": self.exit,
            "commit": self.commit,
            "tree": self.tree,
            "recipe": self.recipe,
            "scope": list(self.scope),
            "scope_tree": self.scope_tree,
            "artifacts": [a.to_json() for a in self.artifacts],
            "summary": self.summary,
            "receipt": self.receipt,
        }
        if self.carried is not None:
            out["carried"] = self.carried
        return out

    @classmethod
    def from_json(cls, data: dict[str, object]) -> Item:
        code = data.get("exit")
        receipt = data.get("receipt")
        carried = data.get("carried")
        return cls(
            id=_s(data, "id"),
            acceptance=_s(data, "acceptance"),
            kind=Kind(_s(data, "kind")),
            status=State(_s(data, "status")),
            command=_strs(data, "command"),
            exit=code if isinstance(code, int) else None,
            commit=_s(data, "commit"),
            tree=_s(data, "tree"),
            recipe=_opt(data, "recipe") or "",
            scope=_strs(data, "scope"),
            scope_tree=_opt(data, "scope_tree") or "",
            artifacts=tuple(Artifact.from_json(a) for a in _dicts(data, "artifacts")),
            summary=_opt(data, "summary") or "",
            receipt=receipt if is_object(receipt) else {},
            carried={k: str(v) for k, v in carried.items()} if is_object(carried) else None,
        )


SCHEMA = "yose.evidence/1"


@dataclass(frozen=True)
class Evidence:
    feature: str
    tip: str
    tree: str
    base: str
    made_at: str
    items: tuple[Item, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "schema": SCHEMA,
            "feature": self.feature,
            "tip": self.tip,
            "tree": self.tree,
            "base": self.base,
            "made_at": self.made_at,
            "items": [i.to_json() for i in self.items],
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> Evidence:
        if data.get("schema") != SCHEMA:
            msg = f"unknown evidence schema {data.get('schema')!r}"
            raise ValueError(msg)
        return cls(
            _s(data, "feature"),
            _s(data, "tip"),
            _s(data, "tree"),
            _s(data, "base"),
            _s(data, "made_at"),
            tuple(Item.from_json(i) for i in _dicts(data, "items")),
        )


@dataclass(frozen=True)
class Waiver:
    acceptance: str
    words: str


@dataclass(frozen=True)
class PointStatus:
    acceptance: str
    state: State
    reasons: tuple[str, ...]
    items: tuple[Item, ...] = ()
    waiver: Waiver | None = None

    def to_json(self) -> dict[str, object]:
        out: dict[str, object] = {
            "acceptance": self.acceptance,
            "state": self.state.value,
            "reasons": list(self.reasons),
            "items": [i.to_json() for i in self.items],
        }
        if self.waiver is not None:
            out["waiver"] = {"words": self.waiver.words}
        return out
