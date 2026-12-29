from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID

PROC = Path("/proc")
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") and "SC_PAGE_SIZE" in os.sysconf_names else 4096
CLK_TCK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") and "SC_CLK_TCK" in os.sysconf_names else 100


@dataclass(frozen=True, slots=True)
class Proc:
    pid: int
    ppid: int
    pgid: int
    sid: int
    start: str
    state: str
    cpu_s: float = 0.0
    cmd: str = ""
    uid: int = -1
    rss: int = 0


def has_proc() -> bool:
    return (PROC / "self" / "stat").is_file()


def inspect(pid: int) -> Proc | Literal["gone", "unknown"]:
    try:
        head, _, tail = (PROC / str(pid) / "stat").read_bytes().rpartition(b")")
        prefix, _, command = head.partition(b"(")
        rest = tail.decode("ascii").split()
        cpu = (int(rest[11]) + int(rest[12])) / CLK_TCK
        if int(prefix.strip()) != pid:
            return "unknown"
        uid = (PROC / str(pid)).stat().st_uid
        return Proc(
            pid,
            int(rest[1]),
            int(rest[2]),
            int(rest[3]),
            str(int(rest[19])),
            rest[0],
            cpu,
            command.decode("utf-8", errors="replace"),  # lossy-ok: display
            uid,
            int(rest[21]) * PAGE,
        )
    except (FileNotFoundError, ProcessLookupError):
        return "gone"
    except (OSError, ValueError, IndexError):
        return "unknown"


def boot_id() -> str | None:
    try:
        return str(UUID((PROC / "sys" / "kernel" / "random" / "boot_id").read_text(encoding="ascii").strip()))
    except (OSError, ValueError):
        return None


def read(pid: int) -> Proc | None:
    row = inspect(pid)
    return row if isinstance(row, Proc) else None


def table() -> dict[int, Proc]:
    rows: dict[int, Proc] = {}
    with contextlib.suppress(OSError):
        for entry in PROC.iterdir():
            if entry.name.isdigit() and (row := read(int(entry.name))) is not None:
                rows[row.pid] = row
    return rows


def proc_start(pid: int | None) -> str | None:
    row = read(pid) if pid else None
    return None if row is None or row.state.startswith(("Z", "X")) else row.start


def alive(pid: int | None, start: str | None = None) -> bool:
    if not pid:
        return False
    if has_proc():
        token = proc_start(pid)
        return token is not None and (not start or token == start)
    return signal0(pid)


def signal0(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def descendants(root: int, rows: dict[int, Proc]) -> list[Proc]:
    kids: dict[int, list[Proc]] = {}
    for row in rows.values():
        kids.setdefault(row.ppid, []).append(row)
    found: list[Proc] = []
    seen = {root}
    todo = [root]
    while todo:
        for kid in kids.get(todo.pop(0), []):
            if kid.pid not in seen:
                seen.add(kid.pid)
                found.append(kid)
                todo.append(kid.pid)
    return found
