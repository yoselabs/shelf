from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Literal

from a2effect.envelope import ErrorEnvelope

if TYPE_CHECKING:
    from collections.abc import Mapping

ErrorKind = Literal["input", "auth", "policy", "infra", "bug"]

_CORE_KINDS: frozenset[str] = frozenset({"input", "auth", "policy", "infra", "bug"})


@dataclass(frozen=True, slots=True)
class _Extension:
    name: str
    base: ErrorKind
    retryable: bool


_KIND_EXTENSIONS: dict[str, _Extension] = {}


def register_error_kind(name: str, *, base: ErrorKind, retryable: bool = False) -> None:
    if name in _CORE_KINDS:
        msg = f"cannot redefine core kind {name!r}"
        raise ValueError(msg)
    if base not in _CORE_KINDS:
        msg = f"extension base must be a core kind, got {base!r}; accepted: {sorted(_CORE_KINDS)}"
        raise ValueError(msg)
    _KIND_EXTENSIONS[name] = _Extension(name=name, base=base, retryable=retryable)


def _resolve_base_kind(kind: str) -> str:
    if kind in _CORE_KINDS:
        return kind
    ext = _KIND_EXTENSIONS.get(kind)
    if ext is None:
        msg = (
            f"unknown kind {kind!r}; accepted core kinds: {sorted(_CORE_KINDS)}; "
            f"register extensions via a2effect.register_error_kind(name, base=...)"
        )
        raise TypeError(msg)
    return ext.base


def _extension_default_retryable(kind: str) -> bool | None:
    ext = _KIND_EXTENSIONS.get(kind)
    return ext.retryable if ext is not None else None


_DEFAULT_HTTP_STATUS: dict[str, int] = {"input": 400, "auth": 401, "policy": 403, "infra": 503, "bug": 500}

_CODE = re.compile(r"^[a-z][a-z0-9_]*$")


class AppError(Exception):
    kind: ClassVar[str]
    code: ClassVar[str]
    retryable: bool = False
    hint: str | None = None
    http_status: ClassVar[int | None] = None
    cli_exit_code: ClassVar[int | None] = None
    kind_label: ClassVar[str | None] = None
    _abstract: ClassVar[bool] = True

    base_kind: str
    details: dict[str, object]

    def __init_subclass__(cls, *, abstract: bool = False, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        cls._abstract = abstract
        own = cls.__dict__
        if "kind" not in own and not abstract:
            msg = (
                f"AppError subclass {cls.__name__!r} must declare a class-level `kind` attribute "
                f"(one of {sorted(_CORE_KINDS)} or a registered extension)"
            )
            raise TypeError(msg)
        if "kind" in own:
            kind = own["kind"]
            if kind not in _CORE_KINDS and kind not in _KIND_EXTENSIONS:
                msg = (
                    f"AppError subclass {cls.__name__!r} declares unknown kind {kind!r}; "
                    f"accepted core kinds: {sorted(_CORE_KINDS)}; "
                    f"register extensions via a2effect.register_error_kind(name, base=...)"
                )
                raise TypeError(msg)
            if kind not in _CORE_KINDS and "retryable" not in own:
                ext_default = _extension_default_retryable(kind)
                if ext_default is not None:
                    type.__setattr__(cls, "retryable", ext_default)
        cls._resolve_http_status(own)
        if "code" not in own and not abstract:
            msg = (
                f"AppError subclass {cls.__name__!r} must declare a class-level `code` "
                f"(snake_case, what went wrong), or be declared abstract=True"
            )
            raise TypeError(msg)
        if "code" in own and not (isinstance(own["code"], str) and _CODE.match(own["code"])):
            msg = f"AppError subclass {cls.__name__!r} declares code {own['code']!r}; a code is snake_case ({_CODE.pattern})"
            raise TypeError(msg)

    @classmethod
    def _resolve_http_status(cls, own: Mapping[str, object]) -> None:
        if "http_status" in own:
            status = own["http_status"]
            if not (type(status) is int and 400 <= status <= 599):
                msg = f"AppError subclass {cls.__name__!r} declares http_status {status!r}; a status is an int from 400 to 599"
                raise TypeError(msg)
            return
        if "kind" not in own:
            return
        own_kind = str(own["kind"])
        parent_kind = getattr(cls.__base__, "kind", None)
        same_kind = parent_kind is not None and _resolve_base_kind(parent_kind) == _resolve_base_kind(own_kind)
        if cls.http_status is None or not same_kind:
            cls.http_status = _DEFAULT_HTTP_STATUS[_resolve_base_kind(own_kind)]

    @classmethod
    def is_abstract(cls) -> bool:
        return cls is AppError or cls.__dict__.get("_abstract", False)

    def __init__(
        self,
        msg: str = "",
        *,
        retryable: bool | None = None,
        hint: str | None = None,
        details: dict[str, object] | None = None,
        cause: BaseException | None = None,
    ) -> None:
        if type(self).is_abstract():
            msg = (
                "cannot instantiate AppError directly; subclass and declare `kind` and `code`"
                if type(self) is AppError
                else f"{type(self).__name__} is abstract; raise a concrete subclass"
            )
            raise TypeError(msg)
        super().__init__(msg)
        self.base_kind = _resolve_base_kind(type(self).kind)
        if retryable is not None:
            self.retryable = retryable
        if hint is not None:
            self.hint = hint
        self.details = details if details is not None else {}
        if cause is not None:
            self.__cause__ = cause

    def to_envelope(self) -> ErrorEnvelope:
        return ErrorEnvelope(
            code=type(self).code,
            message=str(self),
            hint=self.hint,
            retryable=self.retryable,
            details=self.details,
        )

    def to_envelope_dict(self) -> dict[str, object]:
        return self.to_envelope().model_dump()


class InputError(AppError, abstract=True):
    kind = "input"
    http_status = 400
    cli_exit_code = 2


class AuthError(AppError, abstract=True):
    kind = "auth"
    http_status = 401
    cli_exit_code = 77


class PolicyError(AppError, abstract=True):
    kind = "policy"
    http_status = 403
    cli_exit_code = 77


class InfrastructureError(AppError, abstract=True):
    kind = "infra"
    retryable = True
    http_status = 503
    cli_exit_code = 75


def codes(root: type[AppError]) -> dict[str, type[AppError]]:
    found: dict[str, type[AppError]] = {}
    seen: set[type[AppError]] = set()
    stack: list[type[AppError]] = [root]
    while stack:
        cls = stack.pop()
        if cls in seen:
            continue
        seen.add(cls)
        stack.extend(cls.__subclasses__())
        if cls.is_abstract():
            continue
        other = found.get(cls.code)
        if other is not None:
            msg = f"code {cls.code!r} is declared by both {other.__name__} and {cls.__name__}"
            raise ValueError(msg)
        found[cls.code] = cls
    return found
