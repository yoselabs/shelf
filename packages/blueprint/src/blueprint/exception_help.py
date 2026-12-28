from __future__ import annotations

import shlex
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import date

ASK = (
    "run `blueprint exception list`; ask the owner in chat, one question per exception; "
    'record only what they actually said with `blueprint exception yes <id> --said "<their words>"`; '
    "an agent never claims a yes that was not given; reject with `blueprint exception no <id>`"
)


def override_command(row: str, scope: str, reason: str, expires: date | None, adr: str) -> str:
    words = ["blueprint", "exception", "add", "override", row, "--reason", reason]
    if scope:
        words += ["--scope", scope]
    words += ["--expires", expires.isoformat()] if expires is not None else ["--adr", adr]
    return shlex.join(words)
