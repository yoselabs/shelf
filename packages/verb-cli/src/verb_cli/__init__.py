"""A function signature becomes CLI flags, and parsed flags become its keyword arguments.

- :func:`flags_of` reads one :class:`FlagSpec` per parameter: ``Annotated[..., Field(alias=)]``
  names the flag, ``Field(description=)`` is the help (else a type label such as ``text``), ``T | None`` is ``T``, and a type
  outside the scalars (``str``, ``int``, ``float``, ``bool``, ``Path``) is one JSON flag.
- :func:`to_argparse` adds the flags to a parser; ``bool`` is a paired ``--flag/--no-flag``.
  ``Annotated[T, POSITIONAL]`` is a positional argument (``*args`` too, as ``nargs="*"``);
  ``choice_flags_of(fn)`` is ``flags_of`` that maps a ``Literal`` or ``Enum`` to argparse choices.
- :class:`VerbCli` turns ``{name: fn}`` into one parser with a subparser per verb, folds a shared
  parameter class (``--repo``, ``--kb``) into every verb, and parses argv into an :class:`Invocation`.
- :class:`GroupedCli` is the same over ``{name: (group | None, fn)}``: ``<group> <verb>``, or ``<verb>`` without a group.
- :func:`kwargs_of` turns the parsed namespace into keyword arguments, decoding JSON flags
  and validating a model; invalid JSON raises :class:`FlagJsonError`.

Metadata is duck-typed (``alias``, ``description``, ``model_validate``), so pydantic is
what the caller annotates with, not what this module imports.
"""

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
from typing import TYPE_CHECKING, Any, cast, override

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence


class _Positional:
    """Marker: ``Annotated[str, POSITIONAL]`` makes the parameter a positional argument, not a flag."""

    def __repr__(self) -> str:
        return "POSITIONAL"


POSITIONAL = _Positional()


class _Many:
    """Marker: ``Annotated[list[str], MANY]`` is one flag that takes every word after it (``--cards a b``), and may repeat."""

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
    """A refusal of a command line."""


class FlagJsonError(VerbCliError):
    """A JSON flag whose value does not parse; :attr:`flag` names it."""

    def __init__(self, flag: str, value: str, cause: json.JSONDecodeError) -> None:
        self.flag = flag
        self.value = value
        super().__init__(f"{flag}: invalid JSON ({cause})")


_Choices = tuple[tuple[object, ...] | None, type[Enum] | None]  # a closed set of values, and the Enum it came from


@dataclass(frozen=True, slots=True)
class FlagSpec:
    """One parameter as a flag. ``dest`` is the parameter name; ``flag`` is what a user types."""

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
    many: bool = False  # the repeatable flag takes every word after it (``nargs="+"``), not one


def _strip_optional(ann: object) -> object:
    """``T | None`` / ``Optional[T]`` → ``T``; other annotations pass through unchanged."""
    if isinstance(ann, types.UnionType) or typing.get_origin(ann) is typing.Union:
        non_none = [a for a in typing.get_args(ann) if a is not type(None)]
        if len(non_none) == 1:
            return non_none[0]
    return ann


def _type_label(base: object) -> str:
    """The help of a parameter with no description: what kind of value the flag takes."""
    origin = typing.get_origin(base) or base
    if not isinstance(origin, type):
        return "JSON value"
    for kind, label in _LABELS:  # bool before int: bool is an int
        if issubclass(origin, kind):
            return label
    if hasattr(origin, "model_validate"):
        fields = getattr(origin, "model_fields", None)
        return "JSON object {" + ", ".join(f'"{name}": …' for name in fields) + "}" if fields else "JSON object"
    return "JSON value"


def _choices_of(base: object) -> _Choices:
    """The closed set of values of a ``Literal`` or an ``Enum`` (by value), else ``(None, None)``."""
    if typing.get_origin(base) is typing.Literal:
        values = typing.get_args(base)
        return (values, None) if values and len({type(v) for v in values}) == 1 else (None, None)
    if isinstance(base, type) and issubclass(base, Enum):
        values = tuple(m.value for m in base)
        return (values, base) if values and len({type(v) for v in values}) == 1 else (None, None)
    return None, None


def _analyze(pname: str, ann: object) -> tuple[str, object, bool, str | None, bool, bool]:
    """One parameter → ``(flag, base type, needs JSON, help, positional, many)``."""
    alias: str | None = None
    help_text: str | None = None
    positional = False
    many = False
    if typing.get_origin(ann) is typing.Annotated:  # Annotated[base, FieldInfo, ...]
        ann, *metas = typing.get_args(ann)
        for meta in metas:
            alias = alias or getattr(meta, "alias", None)
            help_text = help_text or getattr(meta, "description", None)
            positional = positional or meta is POSITIONAL
            many = many or meta is MANY
    base = _strip_optional(ann)
    help_text = help_text or _type_label(base)
    flag = f"--{(alias or pname.rstrip('_')).replace('_', '-')}"  # `json_` dodges a builtin: the flag is `--json`
    is_scalar = isinstance(base, type) and issubclass(base, _SCALAR_TYPES)
    return flag, base, not is_scalar, help_text, positional, many


def _item_of(base: object) -> type | None:
    """The scalar item type of ``list[scalar]`` (a repeatable flag), else ``None``."""
    args = typing.get_args(base)
    if typing.get_origin(base) is list and len(args) == 1 and isinstance(args[0], type) and issubclass(args[0], _SCALAR_TYPES):
        return None if args[0] is bool else args[0]
    return None


def help_text(text: str | None) -> str | None:
    """``text`` safe as an argparse ``help=`` (argparse %-expands it)."""
    return text.replace("%", "%%") if text else text


def _no_choices(_base: object) -> _Choices:
    return None, None


def flags_of(fn: Callable[..., object]) -> list[FlagSpec]:
    """One :class:`FlagSpec` per parameter of ``fn``, in signature order.

    String annotations (``from __future__ import annotations``) are resolved with their
    ``Annotated`` metadata. ``self`` and ``**kwargs`` are skipped, and so is ``*args`` unless it is
    marked :data:`POSITIONAL`. A class works as well as a function (its ``__init__`` signature).
    A ``Literal`` or an ``Enum`` is one JSON flag; :func:`choice_flags_of` makes it argparse choices.
    """
    return _flags(fn, _no_choices)


def choice_flags_of(fn: Callable[..., object]) -> list[FlagSpec]:
    """:func:`flags_of` that turns a ``Literal`` or an ``Enum`` of one value type into argparse choices instead of a JSON flag."""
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
    if spec.choices is not None:
        return cast("Callable[[str], object]", type(spec.choices[0])) if type(spec.choices[0]) in _CONVERTED else str
    return cast("Callable[[str], object]", spec.base) if spec.base in _CONVERTED else str


def _add_positional(parser: argparse.ArgumentParser, spec: FlagSpec) -> None:
    kwargs: dict[str, Any] = {"metavar": spec.flag.lstrip("-"), "help": help_text(spec.help)}  # pyrefly: ignore[explicit-any]  # boundary: argparse.add_argument's own keywords, passed through
    if spec.repeat is not None:  # a list of scalars: the words, one by one
        kwargs["type"] = _item_type(spec)
        kwargs["nargs"] = "+" if spec.required else "*"
        if not spec.required:
            kwargs["default"] = spec.default
    elif spec.needs_json:
        kwargs["default"] = None
    else:
        kwargs["type"] = _converter(spec)
        kwargs["choices"] = spec.choices
    if spec.repeat is not None:
        pass
    elif spec.variadic:
        kwargs["nargs"] = "*"
    elif not spec.required:
        kwargs["nargs"] = "?"
        kwargs.setdefault("default", spec.default)
    parser.add_argument(spec.dest, **kwargs)


class _OnceAction(argparse.Action):
    """Store the value of a single-value flag; a second ``--flag`` on one command line is a usage error, not a silent overwrite."""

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
        namespace._given_once = given | {self.dest}  # noqa: SLF001
        setattr(namespace, self.dest, values)


def to_argparse(parser: argparse.ArgumentParser, specs: list[FlagSpec]) -> None:
    """Add one argument per spec to ``parser``."""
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
            # No default here: a flag left out is left out of the call, so the function's
            # own default applies, and a default is never decoded as JSON.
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
    """argparse's ``type`` for one item of a repeatable flag: converted, but a ``[`` item of a non-text list is JSON for all of them."""
    convert = spec.repeat if spec.repeat in _CONVERTED else None
    if convert is None:
        return str

    def item(text: str) -> object:
        return text if text.lstrip().startswith("[") else convert(text)

    item.__name__ = getattr(convert, "__name__", "item")
    return item


def _items(spec: FlagSpec, given: list[object]) -> list[object]:
    """The items of a repeatable flag; one item that is a JSON array stands for the whole list (``--tags '["a","b"]'``)."""
    convert = spec.repeat if spec.repeat in _CONVERTED else None
    items = given
    if len(given) == 1 and isinstance(given[0], str) and given[0].lstrip().startswith("["):
        try:
            decoded = json.loads(given[0])
        except json.JSONDecodeError:
            decoded = None  # an item that starts with a bracket is the item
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
    """The keyword arguments ``ns`` holds: JSON flags decoded, a model validated, a JSON flag left out omitted."""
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


from verb_cli.commands import Subparsers, add_command, add_group  # noqa: E402
from verb_cli.lenient import Lenient  # noqa: E402
from verb_cli.verbs import GroupedCli, Invocation, VerbCli  # noqa: E402  (verbs builds on the names above)

_KINDS: dict[str, type] = {"int": int, "float": float, "path": Path, "bool": bool, "str": str}
_KIND_OF: dict[object, str] = {t: k for k, t in _KINDS.items()}


def spec_to_json(spec: FlagSpec) -> dict[str, object]:
    """``spec`` as plain JSON data, enough to rebuild its argparse flag later (:func:`spec_from_json`) without the verb.

    A flag's type is kept as the converter argparse applies (``int``, ``float``, ``path``, ``bool``, ``str``) or ``json``; a JSON
    flag keeps whether its type also takes a string (``text``) or a list of words (``words``), which is what a lenient parse needs.
    ``default`` and ``choices`` must be JSON values themselves (``json.dumps`` says if not). An ``Enum`` is kept as its values
    (``enum`` is not rebuilt).
    """
    members = (
        typing.get_args(spec.base)
        if isinstance(spec.base, types.UnionType) or typing.get_origin(spec.base) is typing.Union
        else (spec.base,)
    )
    return {
        "dest": spec.dest,
        "flag": spec.flag,
        "kind": "json" if spec.needs_json else _KIND_OF.get(spec.base, "str"),
        "text": spec.needs_json and str in members,
        "words": any(typing.get_origin(m) is list and typing.get_args(m) == (str,) for m in members),
        "required": spec.required,
        "default": spec.default,
        "help": spec.help,
        "positional": spec.positional,
        "variadic": spec.variadic,
        "choices": list(spec.choices) if spec.choices is not None else None,
        "repeat": _KIND_OF.get(spec.repeat) if spec.repeat is not None else None,
        "many": spec.many,
    }


def spec_from_json(row: Mapping[str, object]) -> FlagSpec:
    """The :class:`FlagSpec` a row of :func:`spec_to_json` stands for: what argparse and ``kwargs_of`` need, no more."""
    kind = str(row["kind"])
    repeat = _KINDS[str(row["repeat"])] if row.get("repeat") else None
    raw_choices = row.get("choices")
    choices = tuple(cast("Iterable[object]", raw_choices)) if raw_choices is not None else None
    base: object
    if choices is not None:
        base = typing.Literal[choices]  # pyrefly: ignore[not-a-type]  # a type, built from the cached choices
    elif repeat is not None:
        base = list[repeat]
    elif kind == "json":
        parts: list[object] = [str] if row.get("text") else []
        parts += [list[str]] if row.get("words") else []
        base = functools.reduce(operator.or_, parts) if parts else object
    else:
        base = _KINDS[kind]
    return FlagSpec(
        dest=str(row["dest"]),
        flag=str(row["flag"]),
        base=base,
        needs_json=kind == "json",
        required=bool(row["required"]),
        default=row["default"],
        help=cast("str | None", row["help"]),
        positional=bool(row.get("positional", False)),
        variadic=bool(row.get("variadic", False)),
        choices=choices,
        repeat=repeat,
        many=bool(row.get("many", False)),
    )


__all__ = [
    "MANY",
    "POSITIONAL",
    "FlagJsonError",
    "FlagSpec",
    "GroupedCli",
    "Invocation",
    "Lenient",
    "Subparsers",
    "VerbCli",
    "VerbCliError",
    "add_command",
    "add_group",
    "choice_flags_of",
    "flags_of",
    "help_text",
    "kwargs_of",
    "spec_from_json",
    "spec_to_json",
    "to_argparse",
]
