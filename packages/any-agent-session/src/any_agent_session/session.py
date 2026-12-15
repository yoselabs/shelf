"""Who runs this process: the agent session (Codex, then Claude Code), else a CI run, else a person by hand.

Codex comes first because it inherits the variables of a Claude session that started it, while the reverse delegation does not
happen here. Every lookup is best effort: a file that is missing or unreadable leaves the id, and the reason in `problem`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from any_printable import one_line

from any_agent_session import claude, codex

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

Agent = Literal["claude", "codex", "ci", "manual"]
TITLE_MAX = 60
_NOT_CI = {"", "0", "false", "no"}
_SHOWN = {"claude": "Claude session", "codex": "Codex thread"}


@dataclass(frozen=True)
class Session:
    """`id` and `title` are "" when unknown; `where` is `user@host`; `problem` says why a title lookup failed ("" when none did)."""

    agent: Agent
    id: str = ""
    title: str = ""
    where: str = ""
    problem: str = ""

    def label(self) -> str:
        """One line for a person: `Claude session "Title" (7e30e21f)`, `Codex thread 01a23d00`, `manual run (denis@mac)`."""
        if self.agent == "ci":
            return f"CI run ({self.where})"
        if self.agent == "manual":
            return f"manual run ({self.where})"
        short = self.id[:8]
        return f'{_SHOWN[self.agent]} "{self.title}" ({short})' if self.title else f"{_SHOWN[self.agent]} {short}"


def current(env: Mapping[str, str], *, home: Path, user: str, host: str, cwd: Path | None = None) -> Session:
    """The session `env` belongs to. `home` is the account's home directory, `cwd` speeds up the Claude transcript lookup."""
    where = f"{user}@{host}"
    if thread := env.get(codex.ID_ENV, ""):
        found = codex.title(env, home, thread)
        return Session("codex", thread, clean(found.value), where, found.problem)
    if session := env.get(claude.ID_ENV, ""):
        found = claude.title(env, home, session, cwd)
        return Session("claude", session, clean(found.value), where, found.problem)
    if env.get("CI", "").strip().lower() not in _NOT_CI:
        return Session("ci", where=where)
    return Session("manual", where=where)


def clean(title: str) -> str:
    """One line of at most `TITLE_MAX` characters with no `:`, so a reader that splits a label on `:` keeps it whole."""
    colon_free = title.replace(":", " -")
    flat = one_line(colon_free, len(colon_free))
    return flat if len(flat) <= TITLE_MAX else flat[: TITLE_MAX - 1].rstrip() + "…"
