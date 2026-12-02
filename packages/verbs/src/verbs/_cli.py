"""The CLI view of the registry: `<group> <verb> --flags` from `verb-cli`, plus the run that prints and exits."""

from __future__ import annotations

import inspect
import sys
from typing import TYPE_CHECKING, Any

from pydantic import TypeAdapter
from verb_cli import GroupedCli

if TYPE_CHECKING:
    from collections.abc import Sequence

_JSON: TypeAdapter[Any] = TypeAdapter(Any)


class Cli(GroupedCli):
    """The CLI-surface tools as one parser (`verb_cli.GroupedCli`), plus `run`: parse, call, print, exit code."""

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
