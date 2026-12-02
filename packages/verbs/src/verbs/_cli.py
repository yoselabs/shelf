"""The CLI view of the registry: `<group> <verb> --flags`, flags from each signature by `verb-cli`."""

from __future__ import annotations

import argparse
import inspect
import sys
from typing import TYPE_CHECKING, Any

import verb_cli as vc
from pydantic import TypeAdapter
from verb_cli.verbs import Invocation, VerbCli

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

_JSON: TypeAdapter[Any] = TypeAdapter(Any)


class Cli:
    """One parser over the CLI-surface tools: a verb in a group is `<group> <verb>`, one without is `<verb>`."""

    def __init__(
        self, verbs: dict[str, tuple[str | None, Callable[..., Any]]]
    ) -> None:  # Any: a verb's parameters and result are of any type
        self._flat = VerbCli({n: fn for n, (g, fn) in verbs.items() if g is None})
        groups: dict[str, dict[str, Callable[..., Any]]] = {}  # Any: a verb takes and returns any type
        for name, (group, fn) in verbs.items():
            if group is not None:
                groups.setdefault(group, {})[name] = fn
        self._groups = {g: VerbCli(members) for g, members in groups.items()}

    def names(self) -> list[str]:
        """Every verb name, groups flattened."""
        return [*self._flat.verbs, *(n for g in self._groups.values() for n in g.verbs)]

    def parser(self, *, prog: str | None = None) -> argparse.ArgumentParser:
        """The whole tree."""
        parser = argparse.ArgumentParser(prog=prog, description="Commands.")
        head = parser.add_subparsers(dest="_head", metavar="command", required=True)
        for name, fn in self._flat.verbs.items():
            self._leaf(head, self._flat, name, fn).set_defaults(_group=None, _verb=name)
        for group, cli in self._groups.items():
            node = head.add_parser(group, help=f"{group} commands")
            node.set_defaults(_group=group)
            sub = node.add_subparsers(dest="_verb", metavar="command", required=True)
            for name, fn in cli.verbs.items():
                self._leaf(sub, cli, name, fn)
        return parser

    @staticmethod
    def _leaf(sub: Any, cli: VerbCli, name: str, fn: Callable[..., Any]) -> argparse.ArgumentParser:  # Any: argparse's private action type
        doc = inspect.getdoc(fn) or name
        child: argparse.ArgumentParser = sub.add_parser(
            name, help=doc.splitlines()[0], description=doc, formatter_class=argparse.RawDescriptionHelpFormatter
        )
        vc.to_argparse(child, cli.specs(name))
        return child

    def parse(self, argv: Sequence[str] | None = None, *, prog: str | None = None) -> Invocation:
        """Parse `argv`; argparse exits with 2 on a refusal."""
        ns = self.parser(prog=prog).parse_args(argv)
        cli = self._groups[ns._group] if ns._group else self._flat  # noqa: SLF001
        return cli.invocation(ns)

    async def run(self, argv: Sequence[str] | None = None, *, prog: str | None = None) -> int:
        """Parse, call, print: the value on stdout (JSON, or the text as it is), a failure on stderr; the exit code is the error's own.

        A typed error exits with its `cli_exit_code` (1 when it has none); any other failure is a defect with a trace id and exits 1.
        """
        from a2effect import AppError, UnexpectedDefect  # noqa: PLC0415

        from verbs._wire import ErrorWire  # noqa: PLC0415

        call = self.parse(argv, prog=prog)
        try:
            value = call.call()
            if inspect.isawaitable(value):
                value = await value
        except Exception as exc:  # noqa: BLE001 - the boundary: every failure leaves as a message and an exit code
            result = ErrorWire(UnexpectedDefect).result(exc)
            sys.stderr.write(f"{result.content[0].text}\n")  # type: ignore[union-attr]
            return (exc.cli_exit_code if isinstance(exc, AppError) else None) or 1
        sys.stdout.write((value if isinstance(value, str) else _JSON.dump_json(value).decode()) + "\n")
        return 0
