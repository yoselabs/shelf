"""Native host identity and bounded conversation titles. No account or credential files are read."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from any_agent._json import opt_str, record
from any_agent._telemetry import decode

if TYPE_CHECKING:
    from collections.abc import Mapping

TAIL = 512 * 1024


@record
class HostConversation:
    kind: str
    parent_id: str
    title: str | None = None


def _title(path: Path, kind: str, ident: str) -> str | None:
    try:
        with path.open("rb") as stream:
            size = stream.seek(0, 2)
            stream.seek(max(0, size - TAIL))
            if size > TAIL:
                stream.readline(TAIL)
            lines = stream.read(TAIL).split(b"\n")[:-1]
    except FileNotFoundError:
        return None
    for line in reversed(lines):
        row = decode(line)
        if kind == "codex" and row.get("id") == ident:
            name = opt_str(row.get("thread_name"))
        elif kind == "claude" and row.get("type") == "custom-title" and row.get("sessionId") == ident:
            name = opt_str(row.get("customTitle"))
        else:
            continue
        if name:
            return name
    return None


def host_conversation(env: Mapping[str, str], kind: str = "", parent_id: str = "") -> HostConversation | None:
    """Read the explicit host or discover Claude then Codex from injected env. Missing titles are None; I/O failures raise.

    Explicit kind and parent_id must be supplied together, for displaying a saved host independent of the current process.
    Opaque IDs identify a host but only UUIDs are used for native file discovery. Symlinks outside the native root are ignored.
    """
    if bool(kind) != bool(parent_id) or kind not in ("", "claude", "codex"):
        msg = "kind and parent_id must name a Claude or Codex host together"
        raise ValueError(msg)
    if not kind:
        for candidate, variable in (("claude", "CLAUDE_CODE_SESSION_ID"), ("codex", "CODEX_THREAD_ID")):
            if ident := env.get(variable):
                kind, parent_id = candidate, ident
                break
        else:
            return None
    name = None
    if re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", parent_id):
        custom = env.get("CODEX_HOME" if kind == "codex" else "CLAUDE_CONFIG_DIR")
        root = Path(custom) if custom else Path(env["HOME"]) / f".{kind}"
        paths = [root / "session_index.jsonl"] if kind == "codex" else sorted((root / "projects").glob(f"*/{parent_id}.jsonl"))
        for path in paths:
            if path.resolve().is_relative_to(root.resolve()) and (name := _title(path, kind, parent_id)):
                break
    return HostConversation(kind=kind, parent_id=parent_id, title=name)
