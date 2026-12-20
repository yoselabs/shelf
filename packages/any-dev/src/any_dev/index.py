"""The per-user index of live sessions: one pointer file per session under the user's state folder, pruned when read.

The index only says where to look. A session's truth stays in its worktree (``session.json``); a pointer names the worktree and
the supervisor's pid and start token, so a reader tells a live session from a dead one without asking the filesystem of the worktree.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from app_dirs import ensure, state_dir
from atomic_io import atomic_write_json
from content_digest import digest_text
from stream_proc import alive

from any_dev.errors import DevError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from any_dev.record import Record


APP = "any-dev"


class PointerError(DevError):
    """A file in the index folder is not a session pointer."""


@dataclass(frozen=True)
class Listing:
    """The worktrees of live sessions, and what went wrong reading or cleaning the index (None when nothing did)."""

    worktrees: tuple[Path, ...]
    problem: str | None


def index_dir(env: Mapping[str, str], *, home: Path | None = None) -> Path:
    """Where the pointers live: ``$XDG_STATE_HOME/any-dev/sessions``, else ``~/.local/state/any-dev/sessions``."""
    return state_dir(APP, env=env, home=home) / "sessions"


def register(env: Mapping[str, str], record: Record) -> str | None:
    """Write the pointer of the live session ``record`` names; None on success, else a one-line reason it is not in the index.

    An unwritable location costs the pointer only: the session works, ``status`` in the worktree works, ``status --all`` misses it.
    """
    directory = index_dir(env)
    pointer = {"worktree": record.worktree, "pid": record.supervisor_pid, "start": record.supervisor_start}
    try:
        ensure(directory)
        atomic_write_json(directory / f"{digest_text(record.worktree)}.json", pointer, fsync=False)
    except OSError as exc:
        return f"index unavailable ({directory}): {exc}; this session will not appear in `any_dev status --all`"
    return None


def listing(env: Mapping[str, str]) -> Listing:
    """The live sessions of this user. A pointer whose supervisor is gone, whose worktree is gone, or that does not parse is deleted."""
    directory = index_dir(env)
    try:
        pointers = sorted(directory.iterdir())
    except FileNotFoundError:
        return Listing((), None)
    except OSError as exc:
        return Listing((), f"index unavailable ({directory}): {exc}")
    live: list[Path] = []
    stuck: list[str] = []
    for pointer in pointers:
        try:
            try:
                worktree = _live_worktree(pointer.read_text(encoding="utf-8"))
            except PointerError:
                pointer.unlink(missing_ok=True)
                continue
            if worktree is not None:
                live.append(worktree)
            else:
                pointer.unlink(missing_ok=True)
        except OSError as exc:  # unreadable or undeletable: say so, and never take it for a dead session
            stuck.append(f"{pointer.name}: {exc}")
    problem = f"index unavailable ({directory}): {'; '.join(stuck)}" if stuck else None
    return Listing(tuple(live), problem)


def _live_worktree(text: str) -> Path | None:
    """The worktree a pointer names while its supervisor lives, None once it does not; :class:`PointerError` if it is no pointer."""
    try:
        raw = json.loads(text)
        worktree, pid, start = Path(raw["worktree"]), int(raw["pid"]), str(raw["start"])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        msg = f"not a session pointer: {exc}"
        raise PointerError(msg) from exc
    return worktree if alive(pid, start) and worktree.is_dir() else None
