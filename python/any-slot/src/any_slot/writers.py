from __future__ import annotations

import contextlib
import fcntl
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import stream_proc

from any_slot.errors import StateDamagedError

if TYPE_CHECKING:
    from collections.abc import Generator

__all__ = ["Scan", "Writers"]


@dataclass(frozen=True, slots=True)
class Scan:
    found: tuple[int, ...]
    unreadable: tuple[int, ...]


_UNKNOWN = "?"
_LSOF_TIMEOUT_S = 30.0
_COLUMNS = 3


class Writers:
    def __init__(self, *, proc_root: Path = Path("/proc")) -> None:
        self._proc_root = proc_root
        self._threads = threading.Lock()

    def note(self, slot: Path, pgid: int) -> None:
        born = stream_proc.proc_start(pgid) or _UNKNOWN
        with self._exclusive(slot):
            self._store_rows(slot, [*[row for row in self.holders(slot) if row[0] != pgid], (pgid, born)])

    def forget(self, slot: Path, pgid: int) -> None:
        with self._exclusive(slot):
            self._store_rows(slot, [row for row in self.holders(slot) if row[0] != pgid])

    def holders(self, slot: Path) -> list[tuple[int, str]]:
        try:
            lines = self._registry(slot).read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
        now = stream_proc.current_boot() or _UNKNOWN
        rows = [(line, line.split(" ", 2)) for line in lines]
        for line, row in rows:
            if len(row) != _COLUMNS or not row[0].isdigit():
                raise StateDamagedError(str(self._registry(slot)), f"unreadable row {line!r}")
        return [(int(pid), born) for _line, (pid, boot, born) in rows if _same_boot(boot, now)]

    def alive(self, slot: Path) -> tuple[int, ...]:
        return tuple(pgid for pgid, born in self.holders(slot) if self._lives(pgid, born))

    def in_cwd(self, slot: Path) -> tuple[int, ...]:
        return self.scan(slot).found

    def scan(self, slot: Path) -> Scan:
        root = str(slot.resolve())
        mine = {os.getpid(), os.getppid()}
        scan = self._cwd_proc(root) if (self._proc_root / "self").exists() else Scan(tuple(self._cwd_lsof(root)), ())
        return Scan(tuple(sorted(pid for pid in scan.found if pid not in mine)), scan.unreadable)

    def strays(self, slot: Path) -> tuple[int, ...]:
        return tuple(sorted({*self.alive(slot), *self.in_cwd(slot)}))

    def stop(self, slot: Path) -> tuple[int, ...]:
        groups = self.alive(slot)
        rows = stream_proc.table()
        members = [row for row in rows.values() if row.pgid in groups]
        loose = tuple(pid for pid in self.in_cwd(slot) if pid not in {row.pid for row in members})
        for row in members:
            stream_proc.stop_pid(row.pid, row.start)
        for pid in loose:
            stream_proc.stop_pid(pid, stream_proc.proc_start(pid))
        with self._exclusive(slot):
            self._store_rows(slot, [row for row in self.holders(slot) if row[0] not in groups])
        return (*groups, *loose)

    @staticmethod
    def _lives(pgid: int, born: str) -> bool:
        if not stream_proc.group_alive(pgid):
            return False
        now = stream_proc.proc_start(pgid)
        return now is None or born in {_UNKNOWN, now}

    def _cwd_proc(self, root: str) -> Scan:
        found: list[int] = []
        unreadable: list[int] = []
        for pid in stream_proc.table():
            try:
                target = str((self._proc_root / str(pid) / "cwd").readlink())
            except OSError:
                unreadable.append(pid)
                continue
            if _inside(target, root):
                found.append(pid)
        return Scan(tuple(found), tuple(unreadable))

    @staticmethod
    def _cwd_lsof(root: str) -> list[int]:
        done = stream_proc.completed_text(("lsof", "-a", "-d", "cwd", "-Fpn"), capture_output=True, check=False, timeout=_LSOF_TIMEOUT_S)
        found: list[int] = []
        pid = 0
        for line in done.stdout.splitlines():
            if line.startswith("p") and line[1:].isdigit():
                pid = int(line[1:])
            elif line.startswith("n") and pid and _inside(line[1:], root):
                found.append(pid)
        return found

    @staticmethod
    def _registry(slot: Path) -> Path:
        return slot.parent / f"{slot.name}.writers"

    def _store_rows(self, slot: Path, rows: list[tuple[int, str]]) -> None:
        target = self._registry(slot)
        boot = stream_proc.current_boot() or _UNKNOWN
        scratch = target.with_name(f"{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        scratch.write_text("".join(f"{pid} {boot} {born}\n" for pid, born in rows), encoding="utf-8")
        scratch.replace(target)

    @contextlib.contextmanager
    def _exclusive(self, slot: Path) -> Generator[None]:
        with self._threads, self._registry(slot).with_name(f"{self._registry(slot).name}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)


def _inside(target: str, root: str) -> bool:
    return bool(target) and (target == root or target.startswith(root + os.sep))


def _same_boot(noted: str, now: str) -> bool:
    return noted == now or _UNKNOWN in {noted, now}
