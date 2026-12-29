import dataclasses
import typing
from collections.abc import Mapping, Sequence

type Json = Mapping[str, Json] | Sequence[Json] | str | int | float | bool | None


@typing.dataclass_transform(kw_only_default=True, frozen_default=True)
def record[T](cls: type[T]) -> type[T]:
    return dataclasses.dataclass(frozen=True, kw_only=True, slots=True)(cls)


@typing.dataclass_transform(kw_only_default=True)
def mutable[T](cls: type[T]) -> type[T]:
    return dataclasses.dataclass(kw_only=True, slots=True)(cls)


def obj(x: Json) -> dict[str, Json]:
    return x if isinstance(x, dict) else {}


def objs(x: Json) -> list[dict[str, Json]]:
    return [b for b in x if isinstance(b, dict)] if isinstance(x, list) else []


def container(x: Json) -> Json:
    return x if isinstance(x, dict) else x if isinstance(x, list) else None


def num(x: Json) -> int | float:
    return x if isinstance(x, int | float) and x else 0


def opt_int(x: Json) -> int | None:
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def opt_str(x: Json) -> str | None:
    return x if isinstance(x, str) else None


def text(x: object) -> str:
    return x if isinstance(x, str) else "" if x is None else str(x)
