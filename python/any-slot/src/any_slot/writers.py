from __future__ import annotations

import contextlib
import fcntl
import os
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import stream_proc

if TYPE_CHECKING:
    from collections.abc import Generator

__all__ = ["Writers"]

_UNKNOWN = "?"
_LSOF_TIMEOUT_S = 30.0


class Writers:
    def __init__(self, *, proc_root: Path = Path("/proc")) -> None:
        self._proc_root = proc_root
        self._threads = threading.Lock()

    def note(self, slot: Path, pgid: int) -> None:
        born = stream_proc.proc_start(pgid) or _UNKNOWN
        with self._exclusive(slot):
            self._write(slot, [*[row for row in self.holders(slot) if row[0] != pgid], (pgid, born)])

    def forget(self, slot: Path, pgid: int) -> None:
        with self._exclusive(slot):
            self._write(slot, [row for row in self.holders(slot) if row[0] != pgid])

    def holders(self, slot: Path) -> list[tuple[int, str]]:
        try:
            lines = self._file(slot).read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        now = stream_proc.current_boot() or _UNKNOWN
        rows = [line.split(" ", 2) for line in lines]
        return [
            (int(pid), born)
            for pid, boot, born in (row for row in rows if len(row) == len(("pid", "boot", "born")))
            if pid.isdigit() and _same_boot(boot, now)
        ]

    def alive(self, slot: Path) -> tuple[int, ...]:
        return tuple(pgid for pgid, born in self.holders(slot) if self._lives(pgid, born))

    def in_cwd(self, slot: Path) -> tuple[int, ...]:
        root = str(slot.resolve())
        mine = {os.getpid(), os.getppid()}
        found = self._cwd_proc(root) if (self._proc_root / "self").exists() else self._cwd_lsof(root)
        return tuple(sorted(pid for pid in found if pid not in mine))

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
            self._write(slot, [row for row in self.holders(slot) if row[0] not in groups])
        return (*groups, *loose)

    @staticmethod
    def _lives(pgid: int, born: str) -> bool:
        if not stream_proc.group_alive(pgid):
            return False
        now = stream_proc.proc_start(pgid)
        return now is None or born in {_UNKNOWN, now}

    def _cwd_proc(self, root: str) -> list[int]:
        return [pid for pid in stream_proc.table() if _inside(self._cwd_of(pid), root)]

    def _cwd_of(self, pid: int) -> str:
        try:
            return str((self._proc_root / str(pid) / "cwd").readlink())
        except OSError:
            return ""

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
    def _file(slot: Path) -> Path:
        return slot.parent / f"{slot.name}.writers"

    def _write(self, slot: Path, rows: list[tuple[int, str]]) -> None:
        target = self._file(slot)
        boot = stream_proc.current_boot() or _UNKNOWN
        scratch = target.with_name(f"{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        scratch.write_text("".join(f"{pid} {boot} {born}\n" for pid, born in rows), encoding="utf-8")
        scratch.replace(target)

    @contextlib.contextmanager
    def _exclusive(self, slot: Path) -> Generator[None]:
        with self._threads, self._file(slot).with_name(f"{self._file(slot).name}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)


def _inside(target: str, root: str) -> bool:
    return bool(target) and (target == root or target.startswith(root + os.sep))


def _same_boot(noted: str, now: str) -> bool:
    return noted == now or _UNKNOWN in {noted, now}
