from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from git_porcelain.diagnostic_output import redact_output
from git_porcelain.errors import GitUnavailable, failure
from git_porcelain.git_messages import IDENTITY_UNKNOWN, LOCKED

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["Done", "unavailable"]

_TAIL: Final = 600


@dataclass(frozen=True)
class Done:
    rc: int
    raw: bytes
    err: str
    hooks: tuple[str, ...] = ()
    hook_exits: tuple[tuple[str, int], ...] = ()

    @property
    def out(self) -> str:
        # lossy-ok: input
        return self.raw.decode("utf-8", "replace")

    @property
    def tail(self) -> str:
        return redact_output(self.err.strip() or self.out.strip())[-_TAIL:]

    @property
    def output(self) -> str:
        return redact_output((self.out + self.err).strip())


def unavailable(args: Sequence[str], done: Done, *, full_output: bool = False) -> GitUnavailable:
    output = done.output
    hint = "set user.name and user.email" if IDENTITY_UNKNOWN.search(output) else None
    return failure(
        f"git {args[0] if args else ''} exited {done.rc}: {output if full_output else done.tail}",
        done.err or done.out,
        done.rc,
        retryable=LOCKED.search(output) is not None,
        hint=hint,
        output=output,
    )
