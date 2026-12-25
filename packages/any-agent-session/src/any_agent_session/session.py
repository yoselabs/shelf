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
    agent: Agent
    id: str = ""
    title: str = ""
    where: str = ""
    problem: str = ""

    def label(self) -> str:
        if self.agent == "ci":
            return f"CI run ({self.where})"
        if self.agent == "manual":
            return f"manual run ({self.where})"
        short = self.id[:8]
        return f'{_SHOWN[self.agent]} "{self.title}" ({short})' if self.title else f"{_SHOWN[self.agent]} {short}"


def current(env: Mapping[str, str], *, home: Path, user: str, host: str, cwd: Path | None = None) -> Session:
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
    colon_free = title.replace(":", " -")
    flat = one_line(colon_free, len(colon_free))
    return flat if len(flat) <= TITLE_MAX else flat[: TITLE_MAX - 1].rstrip() + "…"
