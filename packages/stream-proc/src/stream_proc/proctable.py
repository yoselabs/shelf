from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING, Literal

from stream_proc import procfs

if TYPE_CHECKING:
    from stream_proc.procfs import Proc

if sys.platform == "darwin":
    from stream_proc import procmac

    def has_table() -> bool:
        return procmac.has_table()

    def boot_id() -> str | None:
        return procmac.boot_id()

    def inspect(pid: int) -> Proc | Literal["gone", "unknown"]:
        return procmac.inspect(pid)

    def table() -> dict[int, Proc]:
        return procmac.table()

    def proc_start(pid: int | None) -> str | None:
        return procmac.proc_start(pid)

    def alive(pid: int | None, start: str | None = None) -> bool:
        return procmac.alive(pid, start)

    def _kids(root: int) -> list[Proc]:
        return procmac.descendants(root)

else:

    def has_table() -> bool:
        return procfs.has_proc()

    def boot_id() -> str | None:
        return procfs.boot_id()

    def inspect(pid: int) -> Proc | Literal["gone", "unknown"]:
        return procfs.inspect(pid)

    def table() -> dict[int, Proc]:
        return procfs.table()

    def proc_start(pid: int | None) -> str | None:
        return procfs.proc_start(pid)

    def alive(pid: int | None, start: str | None = None) -> bool:
        return procfs.alive(pid, start)

    def _kids(root: int) -> list[Proc]:
        return procfs.descendants(root, procfs.table())


def descendants(root: int, rows: dict[int, Proc] | None = None) -> list[Proc]:
    return procfs.descendants(root, rows) if rows is not None else _kids(root)


def group_alive(pgid: int) -> bool:
    if pgid <= 1:
        return False
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def group_rss(pgid: int, rows: dict[int, Proc] | None = None) -> int:
    return sum(row.rss for row in (table() if rows is None else rows).values() if row.pgid == pgid)


def tree_rss(root: int) -> int:
    rows = table()
    own = rows.get(root)
    return (own.rss if own else 0) + sum(row.rss for row in descendants(root, rows))
