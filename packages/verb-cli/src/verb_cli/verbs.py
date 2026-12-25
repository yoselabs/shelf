"""A set of verbs (``{name: function}``) becomes one parser with a subparser per verb.

:class:`VerbCli` is built once from the verbs and an optional ``shared`` class (a dataclass or
any class whose ``__init__`` signature names the parameters). The shared parameters become flags on
every verb; a verb that declares a parameter annotated with that class receives the built instance.
``VerbCli.specs(name)`` is the verb's own flags (shared ones excluded), for a surface other than argv.
"""

from __future__ import annotations

import argparse
import inspect
import sys
import typing
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast, override

import verb_cli as vc

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from verb_cli.lenient import Lenient


@dataclass(frozen=True, slots=True)
class Invocation:
    """A parsed command line: which verb, and the exact arguments to call it with."""

    name: str
    fn: Callable[..., object]
    args: tuple[object, ...]
    kwargs: dict[str, object]
    shared: object = None

    def call(self) -> object:
        """Call the verb. A coroutine function returns its coroutine, for the caller to await."""
        return self.fn(*self.args, **self.kwargs)

    def exit_code(self) -> int:
        """`call()` for a verb that answers with its process exit code."""
        return cast("int", self.call())


class _Parser(argparse.ArgumentParser):
    """An ArgumentParser where a variadic positional may come after flags (``show --repo /r a b``).

    argparse matches an optional-length positional (``nargs="*"``) before the first flag and leaves the later words over;
    a verb's own parser (one with no subcommands) reads its arguments intermixed instead.
    """

    _mixing = False

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Abbreviations are refused on every parser of the tree (``--prev`` never runs ``--preview``); subparsers inherit this class."""
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]

    @override
    def parse_known_args(  # type: ignore[override]
        self, args: Sequence[str] | None = None, namespace: argparse.Namespace | None = None
    ) -> object:
        variadic = any(a.nargs in ("*", "+") and not a.option_strings for a in self._actions)
        if variadic and self._subparsers is None and not self._mixing:
            self._mixing = True
            try:
                return self.parse_known_intermixed_args(args, namespace)
            finally:
                self._mixing = False
        return super().parse_known_args(args, namespace)


def _first_line(text: str | None) -> str | None:
    lines = inspect.cleandoc(text or "").splitlines()
    return lines[0] if lines else None


def _checked_docs(verbs: Mapping[str, object], docs: Mapping[str, str] | None) -> dict[str, str] | None:
    if docs is None:
        return None
    if set(docs) != set(verbs):
        message = f"docs must name every verb and nothing else; differs on {sorted(set(docs) ^ set(verbs))}"
        raise vc.VerbCliError(message)
    return {name: inspect.cleandoc(text) for name, text in docs.items()}


class VerbCli:
    """One parser from ``{name: fn}``; ``shared`` is folded into every verb."""

    def __init__(
        self, verbs: Mapping[str, Callable[..., object]], *, shared: type | None = None, docs: Mapping[str, str] | None = None
    ) -> None:
        """`docs` is each verb's help (first line: the listing; whole: its `-h`); without it the verb's docstring is."""
        self.verbs = dict(verbs)
        self._docs = _checked_docs(self.verbs, docs)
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

    def doc(self, name: str) -> str | None:
        """The verb's help text."""
        return inspect.getdoc(self.verbs[name]) if self._docs is None else self._docs[name]

    def specs(self, name: str) -> list[vc.FlagSpec]:
        """The verb's own flags and positionals, shared parameters excluded."""
        return list(self._specs[name])

    def _specs_of(self, name: str) -> list[vc.FlagSpec]:
        """Every flag the verb's parser reads: its own and the shared ones (what a rewrite of its words must know)."""
        return [*self._specs[name], *self._shared_specs]

    def parser(self, *, prog: str | None = None, description: str | None = None) -> argparse.ArgumentParser:
        """The parser: one subparser per verb, its help the first line of the docstring."""
        parser = _Parser(prog=prog, description=description or "Commands.")
        sub = parser.add_subparsers(dest="_verb", metavar="command", required=True)
        for name in self.verbs:
            doc = self.doc(name)
            child = sub.add_parser(
                name,
                help=vc.help_text(_first_line(doc) or name),
                description=doc or name,
                formatter_class=argparse.RawDescriptionHelpFormatter,
            )
            vc.to_argparse(child, [*self._specs[name], *self._shared_specs])
        return parser

    def invocation(self, ns: argparse.Namespace, *, lenient: Lenient | bool = False) -> Invocation:
        """The call a parsed namespace asks for; ``lenient`` takes a bare word for a JSON flag it does not parse as."""
        from verb_cli.lenient import lenient_kwargs_of  # noqa: PLC0415

        name: str = ns._verb  # noqa: SLF001
        fn = self.verbs[name]
        kwargs = (
            lenient_kwargs_of(ns, self._specs[name], lenient if not isinstance(lenient, bool) else None)
            if lenient
            else vc.kwargs_of(ns, self._specs[name])
        )
        shared = self.shared(**vc.kwargs_of(ns, self._shared_specs)) if self.shared is not None else None
        if shared is not None:
            hints = typing.get_type_hints(fn)
            kwargs.update({pname: shared for pname, hint in hints.items() if hint is self.shared})
        args = _positional_args(fn, kwargs)
        return Invocation(name, fn, args, kwargs, shared)

    def parse(self, argv: Sequence[str] | None = None, *, prog: str | None = None, lenient: Lenient | None = None) -> Invocation:
        """Parse ``argv`` (argparse exits with 2 on a refusal, as usual); ``lenient`` forgives an agent's spellings first."""
        words = list(sys.argv[1:] if argv is None else argv)
        if lenient is not None and words and words[0] in self.verbs:
            from verb_cli.lenient import rewrite  # noqa: PLC0415

            words = [words[0], *rewrite(words[1:], self._specs_of(words[0]), lenient)]
        return self.invocation(self.parser(prog=prog).parse_args(words), lenient=lenient if lenient is not None else False)


class GroupedCli:
    """Verbs in groups: a verb in a group is ``<group> <verb>``, one without a group is ``<verb>``.

    Built from ``{name: (group | None, fn)}``; each group is its own :class:`VerbCli`, so ``specs`` and flags are per group.
    A leading ``<group>_`` is stripped from the verb's name inside its group (``project_delete`` is ``project delete``); two
    verbs of a group that end up with one name are refused. The help is three levels, each as short as it can be: the root names
    every group with its verbs, a group lists its verbs with their required flags, a verb gives its flags.
    """

    def __init__(
        self,
        verbs: Mapping[str, tuple[str | None, Callable[..., object]]],
        *,
        shared: type | None = None,
        descriptions: Mapping[str, str] | None = None,
        docs: Mapping[str, str] | None = None,
    ) -> None:
        """``shared`` is folded into every verb of every group; ``descriptions`` is a line of help per group."""
        self.descriptions = dict(descriptions or {})
        checked = _checked_docs(verbs, docs)
        flat = {n: fn for n, (g, fn) in verbs.items() if g is None}
        self.flat = VerbCli(flat, shared=shared, docs=None if checked is None else {n: checked[n] for n in flat})
        grouped: dict[str, dict[str, Callable[..., object]]] = {}
        leaf_docs: dict[str, dict[str, str]] = {}
        for name, (group, fn) in verbs.items():
            if group is None:
                continue
            leaf = name.removeprefix(f"{group}_") or name
            if leaf in grouped.setdefault(group, {}):
                message = f"{group}: two verbs are called {leaf!r} once the {group}_ prefix is stripped"
                raise vc.VerbCliError(message)
            grouped[group][leaf] = fn
            if checked is not None:
                leaf_docs.setdefault(group, {})[leaf] = checked[name]
        self.groups = {g: VerbCli(members, shared=shared, docs=None if checked is None else leaf_docs[g]) for g, members in grouped.items()}

    def names(self) -> list[str]:
        """Every verb name as typed, groups flattened."""
        return [*self.flat.verbs, *(n for g in self.groups.values() for n in g.verbs)]

    def parser(self, *, prog: str | None = None, description: str | None = None, epilog: str | None = None) -> argparse.ArgumentParser:
        """The whole tree."""
        parser = _Parser(
            prog=prog,
            description=description or "Commands.",
            epilog=epilog or ("Details of a group or a command: add -h after its name." if self.groups else None),
            formatter_class=argparse.RawDescriptionHelpFormatter,  # the app's own description and epilog keep their lines
        )
        head = parser.add_subparsers(
            dest="_head", metavar="command", required=True, help="a group (its verbs are listed under it) or a command"
        )
        for name in self.flat.verbs:
            self._leaf(head, self.flat, name, _first_line(self.flat.doc(name)) or name).set_defaults(_group=None, _verb=name)
        for group, cli in self.groups.items():
            said = self.descriptions.get(group)
            names = " ".join(cli.verbs)
            node = head.add_parser(
                group,
                help=vc.help_text(f"{said} ({names})" if said else names),
                description=vc.help_text(f"{said}\n\n{names}" if said else f"{group}: {names}"),
            )
            node.set_defaults(_group=group)
            sub = node.add_subparsers(dest="_verb", metavar="command", required=True)
            for name in cli.verbs:
                needs = " ".join(f"--{s.flag.removeprefix('--')}" for s in cli.specs(name) if s.required and not s.positional)
                line = _first_line(cli.doc(name)) or name
                self._leaf(sub, cli, name, f"{needs}  {line}" if needs else line)
        return parser

    @staticmethod
    def _leaf(
        sub: argparse._SubParsersAction[_Parser],
        cli: VerbCli,
        name: str,
        help_line: str,
    ) -> argparse.ArgumentParser:
        doc = cli.doc(name)
        child: argparse.ArgumentParser = sub.add_parser(
            name, help=vc.help_text(help_line), description=doc or name, formatter_class=argparse.RawDescriptionHelpFormatter
        )
        vc.to_argparse(child, [*cli.specs(name), *cli._shared_specs])  # noqa: SLF001
        return child

    def _hoisted(self, words: list[str]) -> list[str]:
        """Shared flags written before the command (``--repo /r show``) moved after it, where each verb takes them."""
        specs = {s.flag: s for s in self.flat._shared_specs}  # noqa: SLF001
        lead: list[str] = []
        rest = list(words)
        while rest and rest[0].partition("=")[0] in specs:
            spec = specs[rest[0].partition("=")[0]]
            take = 1 if "=" in rest[0] or (spec.base is bool and not spec.needs_json) or len(rest) < 2 else 2
            lead += rest[:take]
            rest = rest[take:]
        stop = rest.index("--") if "--" in rest else len(rest)
        return [*rest[:stop], *lead, *rest[stop:]]

    def invocation(self, ns: argparse.Namespace, *, lenient: Lenient | bool = False) -> Invocation:
        """The call a parsed namespace asks for."""
        return (self.groups[ns._group] if ns._group else self.flat).invocation(ns, lenient=lenient)  # noqa: SLF001

    def parse(self, argv: Sequence[str] | None = None, *, prog: str | None = None, lenient: Lenient | None = None) -> Invocation:
        """Parse ``argv`` (argparse exits with 2 on a refusal); ``lenient`` forgives an agent's spellings first."""
        words = self._hoisted(list(sys.argv[1:] if argv is None else argv))
        if lenient is not None:
            from verb_cli.lenient import rewrite  # noqa: PLC0415

            if len(words) > 1 and words[0] in self.groups and words[1] in self.groups[words[0]].verbs:
                cli = self.groups[words[0]]
                words = [*words[:2], *rewrite(words[2:], cli._specs_of(words[1]), lenient)]  # noqa: SLF001
            elif words and words[0] in self.flat.verbs:
                words = [words[0], *rewrite(words[1:], self.flat._specs_of(words[0]), lenient)]  # noqa: SLF001
        return self.invocation(self.parser(prog=prog).parse_args(words), lenient=lenient if lenient is not None else False)


def _positional_args(fn: Callable[..., object], kwargs: dict[str, object]) -> tuple[object, ...]:
    """Move arguments into positions when the verb takes ``*args`` or positional-only ones; else all stay keywords."""
    params = inspect.signature(fn).parameters
    var = next((n for n, p in params.items() if p.kind is p.VAR_POSITIONAL), None)
    if var is None and not any(p.kind is p.POSITIONAL_ONLY for p in params.values()):
        return ()
    args: list[object] = []
    for pname, param in params.items():
        if var is not None and pname == var:
            args.extend(cast("Iterable[object]", kwargs.pop(pname, None) or []))
            break
        if param.kind is param.POSITIONAL_ONLY or (var is not None and param.kind is param.POSITIONAL_OR_KEYWORD):
            args.append(kwargs.pop(pname, param.default))
    return tuple(args)
