"""An answer that is a verdict: the text a person reads and the exit code a script reads, in one value."""

from __future__ import annotations

import inspect
import typing
from typing import TYPE_CHECKING

from pydantic import BaseModel

from verbs._reply import Reply

if TYPE_CHECKING:
    from collections.abc import Callable


class Outcome(BaseModel):
    """`output` is what the verb prints, `exit_code` how it ended (0 clean, 1 findings; a refusal is an error, not an outcome).

    The CLI prints `output` as it is and exits with `exit_code`; MCP and the API send both fields. It is the one return type whose
    schema MCP advertises, because an agent reads the code.
    """

    exit_code: int
    output: str


def returns_outcome(fn: Callable[..., object]) -> bool:
    """Whether the function is declared to return an `Outcome` (or a `Reply` of one)."""
    hint = typing.get_type_hints(inspect.unwrap(fn)).get("return")
    if typing.get_origin(hint) is Reply:
        hint = typing.get_args(hint)[0]
    return hint is Outcome
