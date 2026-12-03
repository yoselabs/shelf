"""A Codex thread's name: `<codex home>/session_index.jsonl` holds one `{"id", "thread_name"}` line per rename, the last one current.

A thread nobody named (every `codex exec` run) has no line, so it is known by its id.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from any_agent_session.jsonl_tail import Found, latest

if TYPE_CHECKING:
    from collections.abc import Mapping

ID_ENV = "CODEX_THREAD_ID"


def title(env: Mapping[str, str], home: Path, thread: str) -> Found:
    root = Path(env["CODEX_HOME"]) if env.get("CODEX_HOME") else home / ".codex"
    return latest(root / "session_index.jsonl", thread, lambda record: _name(record, thread))


def _name(record: Mapping[str, object], thread: str) -> str:
    value = record.get("thread_name")
    return value if record.get("id") == thread and isinstance(value, str) else ""
