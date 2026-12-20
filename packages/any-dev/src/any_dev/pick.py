"""Which session and which service a verb means: the worktree it is run in, or one of the user's other live sessions."""

from __future__ import annotations

import webbrowser
from typing import TYPE_CHECKING

from any_dev.client import SessionError, observe
from any_dev.layout import DIR
from any_dev.overview import live_sessions, session_name
from any_dev.spec import SPEC_PATH

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from any_dev.client import Status
    from any_dev.record import Row


def pick_session(env: Mapping[str, str], *, root: Path | None, name: str | None, cwd: Path) -> Status:
    """The live session a verb acts on.

    ``name`` (a prefix of ``<repo>@<folder>``) selects among all of the user's sessions. Else ``root``, else the worktree ``cwd``
    is in (it has a spec or session files); else, from outside any worktree, the only live session. Several of them are refused
    with the list, never guessed.
    """
    if name is None:
        here = root if root is not None else _worktree_of(cwd)
        if here is not None:
            seen = observe(here)
            if not seen.live or seen.record is None:
                msg = f"no session is running in {seen.layout.root}"
                raise SessionError(msg)
            return seen
    sessions, problem = live_sessions(env)
    matching = [seen for seen in sessions if name is None or session_name(seen).startswith(name)]
    if len(matching) == 1:
        return matching[0]
    if not matching:
        wanted = f" named {name!r}" if name is not None else ""
        msg = f"no live session{wanted}" + (f" ({problem})" if problem else "")
        raise SessionError(msg)
    listed = "\n".join(f"  {session_name(seen)}  {seen.layout.root}" for seen in matching)
    msg = f"{len(matching)} sessions match; run it in a worktree or name one with --session:\n{listed}"
    raise SessionError(msg)


def pick_service(status: Status, name: str | None) -> Row:
    """The service ``name``; without a name the primary one, or the only one."""
    rows = status.services
    if name is not None:
        for row in rows:
            if row.name == name:
                return row
        msg = f"no service {name!r} (have: {', '.join(row.name for row in rows)})"
        raise SessionError(msg)
    primary = [row for row in rows if row.primary]
    if len(primary) == 1:
        return primary[0]
    if len(rows) == 1:
        return rows[0]
    msg = f"which service? (have: {', '.join(row.name for row in rows)}); mark one `primary = true` to make it the default"
    raise SessionError(msg)


def open_in_browser(url: str) -> bool:
    """Open ``url`` with the platform's opener (``$BROWSER`` first); False when none took it."""
    return webbrowser.open(url)


def _worktree_of(cwd: Path) -> Path | None:
    for folder in (cwd, *cwd.parents):
        if (folder / SPEC_PATH).is_file() or (folder / DIR).is_dir():
            return folder
    return None
