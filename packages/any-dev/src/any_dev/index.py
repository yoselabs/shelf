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
    pass


@dataclass(frozen=True)
class Listing:
    worktrees: tuple[Path, ...]
    problem: str | None


def index_dir(env: Mapping[str, str], *, home: Path | None = None) -> Path:
    return state_dir(APP, env=env, home=home) / "sessions"


def register(env: Mapping[str, str], record: Record) -> str | None:
    directory = index_dir(env)
    pointer = {"worktree": record.worktree, "pid": record.supervisor_pid, "start": record.supervisor_start}
    try:
        ensure(directory)
        atomic_write_json(directory / f"{digest_text(record.worktree)}.json", pointer, fsync=False)
    except OSError as exc:
        return f"index unavailable ({directory}): {exc}; this session will not appear in `any_dev status --all`"
    return None


def listing(env: Mapping[str, str]) -> Listing:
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
        except OSError as exc:
            stuck.append(f"{pointer.name}: {exc}")
    problem = f"index unavailable ({directory}): {'; '.join(stuck)}" if stuck else None
    return Listing(tuple(live), problem)


def _live_worktree(text: str) -> Path | None:
    try:
        raw = json.loads(text)
        worktree, pid, start = Path(raw["worktree"]), int(raw["pid"]), str(raw["start"])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        msg = f"not a session pointer: {exc}"
        raise PointerError(msg) from exc
    return worktree if alive(pid, start) and worktree.is_dir() else None
