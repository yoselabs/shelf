"""A Claude Code session's title: the desktop app and the CLI both keep the transcript at `<claude dir>/projects/<project>/<id>.jsonl`.

The sidebar title is the last `custom-title` record (the desktop app writes it, the CLI on `/rename`); without one, the last `ai-title`.
The project folder is the session's start directory with every non-alphanumeric character turned into `-`; a gate may run elsewhere,
so a miss on that guess searches every project folder for the id.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from any_agent_session.jsonl_tail import Found, latest

if TYPE_CHECKING:
    from collections.abc import Mapping

ID_ENV = "CLAUDE_CODE_SESSION_ID"
_SAFE_ID = re.compile(r"[A-Za-z0-9-]+")


def transcript(env: Mapping[str, str], home: Path, session: str, cwd: Path | None = None) -> Path | None:
    """The session's transcript file, or None when there is none (or the id could name another path)."""
    if not _SAFE_ID.fullmatch(session):
        return None
    projects = (Path(env["CLAUDE_CONFIG_DIR"]) if env.get("CLAUDE_CONFIG_DIR") else home / ".claude") / "projects"
    if cwd is not None:
        guess = projects / re.sub(r"[^A-Za-z0-9]", "-", str(cwd)) / f"{session}.jsonl"
        if guess.is_file():
            return guess
    return next(iter(sorted(projects.glob(f"*/{session}.jsonl"))), None)


def title(env: Mapping[str, str], home: Path, session: str, cwd: Path | None = None) -> Found:
    path = transcript(env, home, session, cwd)
    if path is None:
        return Found()
    named = latest(path, '"custom-title"', lambda record: _text(record, "custom-title", "customTitle"))
    if named.value:
        return named
    auto = latest(path, '"ai-title"', lambda record: _text(record, "ai-title", "aiTitle"))
    return Found(auto.value, auto.problem or named.problem)


def _text(record: Mapping[str, object], kind: str, key: str) -> str:
    value = record.get(key)
    return value if record.get("type") == kind and isinstance(value, str) else ""
