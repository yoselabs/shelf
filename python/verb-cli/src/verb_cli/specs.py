from __future__ import annotations

import argparse
import functools
import inspect
import json
import operator
import types
import typing
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, override

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence


class _Positional:
    def __repr__(self) -> str:
        return "POSITIONAL"


POSITIONAL = _Positional()


class _Many:
    def __repr__(self) -> str:
        return "MANY"


MANY = _Many()

_SCALAR_TYPES = (str, int, float, bool, Path)
_CONVERTED = (int, float, Path)
_LABELS: tuple[tuple[type | tuple[type, ...], str], ...] = (
    (bool, "true or false"),
    (Path, "path"),
    (int, "integer"),
    (float, "number"),
    (str, "text"),
    ((list, tuple, set, frozenset), "JSON array"),
    (dict, "JSON object"),
)


class VerbCliError(Exception):
    pass


class FlagJsonError(VerbCliError):
    def __init__(self, flag: str, value: str, cause: json.JSONDecodeError) -> None:
        self.flag = flag
        self.value = value
        super().__init__(f"{flag}: invalid JSON ({cause})")


_Choices = tuple[tuple[object, ...] | None, type[Enum] | None]


@dataclass(frozen=True, slots=True)
class FlagSpec:
    dest: str
    flag: str
    base: object
    needs_json: bool
    required: bool
    default: object
    help: str | None
    positional: bool = False
    variadic: bool = False
    choices: tuple[object, ...] | None = None
    enum: type[Enum] | None = None
    repeat: type | None = None
    many: bool = False


def _strip_optional(ann: object) -> object:
    if isinstance(ann, types.UnionType) or typing.get_origin(ann) is typing.Union:
        non_none = [a for a in typing.get_args(ann) if a is not type(None)]
        if len(non_none) == 1:
            return non_none[0]
    return ann


def _type_label(base: object) -> str:
    origin = typing.get_origin(base) or base
    if not isinstance(origin, type):
        return "JSON value"
    for kind, label in _LABELS:
        if issubclass(origin, kind):
            return label
    if hasattr(origin, "model_validate"):
        fields = getattr(origin, "model_fields", None)
        return "JSON object {" + ", ".join(f'"{name}": …' for name in fields) + "}" if fields else "JSON object"
    return "JSON value"


def _choices_of(base: object) -> _Choices:
    if typing.get_origin(base) is typing.Literal:
        values = typing.get_args(base)
        return (values, None) if values and len({type(v) for v in values}) == 1 else (None, None)
    if isinstance(base, type) and issubclass(base, Enum):
        values = tuple(map(operator.attrgetter("value"), list[Enum](base)))
        return (values, base) if values and len({type(v) for v in values}) == 1 else (None, None)
    return None, None


def _analyze(pname: str, ann: object) -> tuple[str, object, bool, str | None, bool, bool]:
    alias: str | None = None
    help_text: str | None = None
    positional = False
    many = False
    if typing.get_origin(ann) is typing.Annotated:
        ann, *metas = typing.get_args(ann)
        for meta in metas:
            alias = alias or getattr(meta, "alias", None)
            help_text = help_text or getattr(meta, "description", None)
            positional = positional or meta is POSITIONAL
            many = many or meta is MANY
    base = _strip_optional(ann)
    help_text = help_text or _type_label(base)
    flag = f"--{(alias or pname.rstrip('_')).replace('_', '-')}"
    is_scalar = isinstance(base, type) and issubclass(base, _SCALAR_TYPES)
    return flag, base, not is_scalar, help_text, positional, many


def _item_of(base: object) -> type | None:
    args = typing.get_args(base)
    if typing.get_origin(base) is list and len(args) == 1 and isinstance(args[0], type) and issubclass(args[0], _SCALAR_TYPES):
        return None if args[0] is bool else args[0]
    return None


def help_text(text: str | None) -> str | None:
    return text.replace("%", "%%") if text else text


def _no_choices(_base: object) -> _Choices:
    return None, None


def flags_of(fn: Callable[..., object]) -> list[FlagSpec]:
    return _flags(fn, _no_choices)


def choice_flags_of(fn: Callable[..., object]) -> list[FlagSpec]:
    return _flags(fn, _choices_of)


def _flags(fn: Callable[..., object], choices_of: Callable[[object], _Choices]) -> list[FlagSpec]:
    hints = typing.get_type_hints(fn, include_extras=True)
    specs: list[FlagSpec] = []
    for pname, param in inspect.signature(fn).parameters.items():
        if pname == "self" or param.kind is param.VAR_KEYWORD:
            continue
        flag, base, needs_json, help_text, positional, many = _analyze(pname, hints.get(pname, str))
        variadic = param.kind is param.VAR_POSITIONAL
        if variadic and not positional:
            continue
        values, enum_type = choices_of(base)
        item = _item_of(base)
        if item is not None:
            needs_json = False
        if values is not None:
            needs_json = False
        if many and (item is None or positional):
            message = f"{pname}: MANY marks a flag of a list of text, numbers or paths (a positional list is POSITIONAL)"
            raise VerbCliError(message)
        if positional and base is bool:
            message = f"{pname}: a bool is a flag, not a positional argument"
            raise VerbCliError(message)
        required = param.default is inspect.Parameter.empty and not variadic
        specs.append(
            FlagSpec(
                dest=pname,
                flag=flag,
                base=base,
                needs_json=needs_json,
                required=required,
                default=None if required or variadic else param.default,
                help=help_text,
                positional=positional,
                variadic=variadic,
                choices=values,
                enum=enum_type,
                repeat=item,
                many=many,
            )
        )
    return specs


def _converter(spec: FlagSpec) -> Callable[[str], object]:
    wanted = spec.base if spec.choices is None else type(spec.choices[0])
    return next((kind for kind in _CONVERTED if kind is wanted), str)


def _add_positional(parser: argparse.ArgumentParser, spec: FlagSpec) -> None:
    add = functools.partial(parser.add_argument, spec.dest, metavar=spec.flag.lstrip("-"), help=help_text(spec.help))
    if spec.repeat is not None:
        if spec.required:
            add(type=_item_type(spec), nargs="+")
        else:
            add(type=_item_type(spec), nargs="*", default=spec.default)
        return
    nargs = "*" if spec.variadic else None if spec.required else "?"
    if spec.needs_json:
        add(nargs=nargs, default=None)
    elif nargs == "?":
        add(nargs=nargs, type=_converter(spec), choices=spec.choices, default=spec.default)
    else:
        add(nargs=nargs, type=_converter(spec), choices=spec.choices)


class _OnceAction(argparse.Action):
    @override
    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[str] | None,
        option_string: str | None = None,
    ) -> None:
        given: set[str] = getattr(namespace, "_given_once", None) or set()
        if self.dest in given:
            parser.error(f"{option_string or self.dest} was given twice")
        vars(namespace)["_given_once"] = given | {self.dest}
        setattr(namespace, self.dest, values)


def to_argparse(parser: argparse.ArgumentParser, specs: list[FlagSpec]) -> None:
    for spec in specs:
        if spec.positional:
            _add_positional(parser, spec)
        elif spec.base is bool and not spec.needs_json:
            action = argparse.BooleanOptionalAction
            parser.add_argument(
                spec.flag, dest=spec.dest, action=action, default=spec.default, required=spec.required, help=help_text(spec.help)
            )
        elif spec.repeat is not None:
            parser.add_argument(
                spec.flag,
                dest=spec.dest,
                action="extend" if spec.many else "append",
                nargs="+" if spec.many else None,
                type=_item_type(spec),
                default=None,
                required=spec.required,
                help=help_text(spec.help),
            )
        elif spec.needs_json:
            parser.add_argument(
                spec.flag, dest=spec.dest, action=_OnceAction, default=None, required=spec.required, help=help_text(spec.help)
            )
        else:
            parser.add_argument(
                spec.flag,
                dest=spec.dest,
                action=_OnceAction,
                type=_converter(spec),
                choices=spec.choices,
                default=spec.default,
                required=spec.required,
                help=help_text(spec.help),
            )


def _item_type(spec: FlagSpec) -> Callable[[str], object]:
    convert = spec.repeat if spec.repeat in _CONVERTED else None
    if convert is None:
        return str

    def item(text: str) -> object:
        return text if text.lstrip().startswith("[") else convert(text)

    item.__name__ = getattr(convert, "__name__", "item")
    return item


def _items(spec: FlagSpec, given: list[object]) -> list[object]:
    convert = spec.repeat if spec.repeat in _CONVERTED else None
    items = given
    if len(given) == 1 and isinstance(given[0], str) and given[0].lstrip().startswith("["):
        try:
            decoded = json.loads(given[0])
        except json.JSONDecodeError:
            decoded = None
        if isinstance(decoded, list):
            items = decoded
    if convert is None:
        return items
    try:
        return [convert(item) if isinstance(item, str) else item for item in items]
    except ValueError as exc:
        msg = f"{spec.flag}: {exc}"
        raise VerbCliError(msg) from exc


def kwargs_of(ns: argparse.Namespace, specs: list[FlagSpec]) -> dict[str, object]:
    kwargs: dict[str, object] = {}
    for spec in specs:
        value = getattr(ns, spec.dest)
        if spec.needs_json and value is None:
            continue
        if spec.repeat is not None:
            if value is None or (spec.positional and not spec.required and value == []):
                continue
            kwargs[spec.dest] = _items(spec, value)
            continue
        if spec.needs_json and isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError as exc:
                raise FlagJsonError(spec.flag, value, exc) from exc
            validate = getattr(spec.base, "model_validate", None) if isinstance(spec.base, type) else None
            if validate is not None:
                value = validate(value)
        if spec.enum is not None and value is not None:
            value = spec.enum(value)
        kwargs[spec.dest] = value
    return kwargs
