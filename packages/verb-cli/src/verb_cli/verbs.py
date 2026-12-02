"""A set of verbs (``{name: function}``) becomes one parser with a subparser per verb.

:class:`VerbCli` is built once from the verbs and an optional ``shared`` class (a dataclass or
any class whose ``__init__`` signature names the parameters). The shared parameters become flags on
every verb; a verb that declares a parameter annotated with that class receives the built instance.
``VerbCli.specs(name)`` is the verb's own flags (shared ones excluded), for a surface other than argv.
"""

from __future__ import annotations

import argparse
import inspect
import typing
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import verb_cli as vc

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence


@dataclass(frozen=True, slots=True)
class Invocation:
    """A parsed command line: which verb, and the exact arguments to call it with."""

    name: str
    fn: Callable[..., Any]  # Any: a verb's parameters and defaults are of any type
    args: tuple[Any, ...]  # Any: a verb's parameters and defaults are of any type
    kwargs: dict[str, Any]  # Any: a verb's parameters and defaults are of any type
    shared: Any = None  # Any: a verb's parameters and defaults are of any type

    def call(self) -> Any:  # Any: a verb's parameters and defaults are of any type
        """Call the verb. A coroutine function returns its coroutine, for the caller to await."""
        return self.fn(*self.args, **self.kwargs)


def _first_line(text: str | None) -> str | None:
    lines = inspect.cleandoc(text or "").splitlines()
    return lines[0] if lines else None


class VerbCli:
    """One parser from ``{name: fn}``; ``shared`` is folded into every verb."""

    def __init__(
        self, verbs: Mapping[str, Callable[..., Any]], *, shared: type | None = None
    ) -> None:  # Any: a verb's parameters and defaults are of any type
        self.verbs = dict(verbs)
        self.shared = shared
        self._shared_specs = vc.choice_flags_of(shared) if shared is not None else []
        self._specs: dict[str, list[vc.FlagSpec]] = {}
        for name, fn in self.verbs.items():
            specs = [s for s in vc.choice_flags_of(fn) if shared is None or s.base is not shared]
            clash = {s.dest for s in specs} & {s.dest for s in self._shared_specs}
            if clash:
                message = f"{name}: parameter {sorted(clash)} is also a shared parameter"
                raise vc.VerbCliError(message)
            self._specs[name] = specs

    def specs(self, name: str) -> list[vc.FlagSpec]:
        """The verb's own flags and positionals, shared parameters excluded."""
        return list(self._specs[name])

    def parser(self, *, prog: str | None = None, description: str | None = None) -> argparse.ArgumentParser:
        """The parser: one subparser per verb, its help the first line of the docstring."""
        parser = argparse.ArgumentParser(prog=prog, description=description or "Commands.")
        sub = parser.add_subparsers(dest="_verb", metavar="command", required=True)
        for name, fn in self.verbs.items():
            doc = inspect.getdoc(fn)
            child = sub.add_parser(
                name, help=_first_line(doc) or name, description=doc or name, formatter_class=argparse.RawDescriptionHelpFormatter
            )
            vc.to_argparse(child, [*self._specs[name], *self._shared_specs])
        return parser

    def invocation(self, ns: argparse.Namespace) -> Invocation:
        """The call a parsed namespace asks for."""
        name: str = ns._verb  # noqa: SLF001
        fn = self.verbs[name]
        kwargs = vc.kwargs_of(ns, self._specs[name])
        shared = self.shared(**vc.kwargs_of(ns, self._shared_specs)) if self.shared is not None else None
        if shared is not None:
            hints = typing.get_type_hints(fn)
            kwargs.update({pname: shared for pname, hint in hints.items() if hint is self.shared})
        args = _positional_args(fn, kwargs)
        return Invocation(name, fn, args, kwargs, shared)

    def parse(self, argv: Sequence[str] | None = None, *, prog: str | None = None) -> Invocation:
        """Parse ``argv`` (argparse exits with 2 on a refusal, as usual)."""
        return self.invocation(self.parser(prog=prog).parse_args(argv))


class GroupedCli:
    """Verbs in groups: a verb in a group is ``<group> <verb>``, one without a group is ``<verb>``.

    Built from ``{name: (group | None, fn)}``; each group is its own :class:`VerbCli`, so ``specs`` and flags are per group.
    A leading ``<group>_`` is stripped from the verb's name inside its group (``project_delete`` is ``project delete``); two
    verbs of a group that end up with one name are refused. The help is three levels, each as short as it can be: the root names
    every group with its verbs, a group lists its verbs with their required flags, a verb gives its flags.
    """

    def __init__(self, verbs: Mapping[str, tuple[str | None, Callable[..., Any]]]) -> None:  # Any: a verb takes and returns any type
        self.flat = VerbCli({n: fn for n, (g, fn) in verbs.items() if g is None})
        grouped: dict[str, dict[str, Callable[..., Any]]] = {}  # Any: a verb takes and returns any type
        for name, (group, fn) in verbs.items():
            if group is None:
                continue
            leaf = name.removeprefix(f"{group}_") or name
            if leaf in grouped.setdefault(group, {}):
                message = f"{group}: two verbs are called {leaf!r} once the {group}_ prefix is stripped"
                raise vc.VerbCliError(message)
            grouped[group][leaf] = fn
        self.groups = {g: VerbCli(members) for g, members in grouped.items()}

    def names(self) -> list[str]:
        """Every verb name as typed, groups flattened."""
        return [*self.flat.verbs, *(n for g in self.groups.values() for n in g.verbs)]

    def parser(self, *, prog: str | None = None, description: str | None = None) -> argparse.ArgumentParser:
        """The whole tree."""
        parser = argparse.ArgumentParser(
            prog=prog,
            description=description or "Commands.",
            epilog="Details of a group or a command: add -h after its name." if self.groups else None,
        )
        head = parser.add_subparsers(dest="_head", metavar="command", required=True)
        for name, fn in self.flat.verbs.items():
            self._leaf(head, self.flat, name, fn, _first_line(inspect.getdoc(fn)) or name).set_defaults(_group=None, _verb=name)
        for group, cli in self.groups.items():
            node = head.add_parser(group, help=" ".join(cli.verbs), description=f"{group}: " + " ".join(cli.verbs))
            node.set_defaults(_group=group)
            sub = node.add_subparsers(dest="_verb", metavar="command", required=True)
            for name, fn in cli.verbs.items():
                needs = " ".join(f"--{s.flag.removeprefix('--')}" for s in cli.specs(name) if s.required and not s.positional)
                line = _first_line(inspect.getdoc(fn)) or name
                self._leaf(sub, cli, name, fn, f"{needs}  {line}" if needs else line)
        return parser

    @staticmethod
    def _leaf(sub: Any, cli: VerbCli, name: str, fn: Callable[..., Any], help_line: str) -> argparse.ArgumentParser:  # Any: argparse's type
        doc = inspect.getdoc(fn)
        child: argparse.ArgumentParser = sub.add_parser(
            name, help=help_line, description=doc or name, formatter_class=argparse.RawDescriptionHelpFormatter
        )
        vc.to_argparse(child, cli.specs(name))
        return child

    def invocation(self, ns: argparse.Namespace) -> Invocation:
        """The call a parsed namespace asks for."""
        return (self.groups[ns._group] if ns._group else self.flat).invocation(ns)  # noqa: SLF001

    def parse(self, argv: Sequence[str] | None = None, *, prog: str | None = None) -> Invocation:
        """Parse ``argv`` (argparse exits with 2 on a refusal)."""
        return self.invocation(self.parser(prog=prog).parse_args(argv))


def _positional_args(fn: Callable[..., Any], kwargs: dict[str, Any]) -> tuple[Any, ...]:
    """Move arguments into positions when the verb takes ``*args`` or positional-only ones; else all stay keywords."""
    params = inspect.signature(fn).parameters
    var = next((n for n, p in params.items() if p.kind is p.VAR_POSITIONAL), None)
    if var is None and not any(p.kind is p.POSITIONAL_ONLY for p in params.values()):
        return ()
    args: list[Any] = []
    for pname, param in params.items():
        if var is not None and pname == var:
            args.extend(kwargs.pop(pname, None) or [])
            break
        if param.kind is param.POSITIONAL_ONLY or (var is not None and param.kind is param.POSITIONAL_OR_KEYWORD):
            args.append(kwargs.pop(pname, param.default))
    return tuple(args)
