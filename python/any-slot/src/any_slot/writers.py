from __future__ import annotations

import calendar
import contextlib
import fcntl
import os
import re
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

__all__ = ["Ask", "Writers", "ask_process_table"]

type Ask = Callable[[tuple[str, ...]], str]

_FIXED = {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
_LSTART = "%a %b %d %H:%M:%S %Y"
_UNKNOWN = "?"
_PENDING = "?"
_SYSCTL = ("/usr/sbin/sysctl", "/sbin/sysctl", "sysctl")


def ask_process_table(argv: tuple[str, ...]) -> str:
    try:
        return subprocess.run(argv, check=False, capture_output=True, text=True, env={**os.environ, **_FIXED}).stdout
    except OSError:
        return ""


class Writers:
    def __init__(
        self,
        *,
        ask: Ask = ask_process_table,
        boot_id: Path = Path("/proc/sys/kernel/random/boot_id"),
        proc_root: Path = Path("/proc"),
    ) -> None:
        self._ask = ask
        self._boot_id = boot_id
        self._proc_root = proc_root
        self._boot_known: list[str] = []
        self._threads = threading.Lock()

    def note(self, slot: Path, pgid: int) -> None:
        with self._exclusive(slot):
            self._write(slot, [*self.holders(slot), (pgid, _PENDING)])
        born = self._born(pgid)
        with self._exclusive(slot):
            self._write(slot, [(pid, born if pid == pgid and noted == _PENDING else noted) for pid, noted in self.holders(slot)])

    def forget(self, slot: Path, pgid: int) -> None:
        with self._exclusive(slot):
            self._write(slot, [row for row in self.holders(slot) if row[0] != pgid])

    def holders(self, slot: Path) -> list[tuple[int, str]]:
        try:
            lines = self._file(slot).read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        now = self._boot()
        rows = [(pid, *rest.partition(" ")) for pid, _, rest in (line.partition(" ") for line in lines)]
        return [(int(pid), born) for pid, boot, sep, born in rows if pid.isdigit() and sep and _same_boot(boot, now)]

    def alive(self, slot: Path) -> tuple[int, ...]:
        out: list[int] = []
        for pgid, born in self.holders(slot):
            try:
                os.killpg(pgid, 0)
            except (ProcessLookupError, PermissionError):
                continue
            now = self._born(pgid)
            if not now or now == born or not born.isdigit():
                out.append(pgid)
        return tuple(out)

    def in_cwd(self, slot: Path) -> tuple[int, ...]:
        root = str(slot.resolve())
        mine = {os.getpid(), os.getppid()}
        found = self._cwd_proc(root) if (self._proc_root / "self").exists() else self._cwd_lsof(root)
        return tuple(sorted(pid for pid in found if pid not in mine))

    def strays(self, slot: Path) -> tuple[int, ...]:
        return tuple(sorted({*self.alive(slot), *self.in_cwd(slot)}))

    def stop(self, slot: Path) -> tuple[int, ...]:
        groups = self.alive(slot)
        loose = tuple(pid for pid in self.in_cwd(slot) if pid not in groups)
        for pgid in groups:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(pgid, signal.SIGKILL)
        for pid in loose:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)
        with self._exclusive(slot):
            self._write(slot, [row for row in self.holders(slot) if row[0] not in groups])
        return (*groups, *loose)

    def _cwd_proc(self, root: str) -> list[int]:
        found: list[int] = []
        for entry in self._proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                target = str((entry / "cwd").readlink())
            except OSError:
                continue
            if target == root or target.startswith(root + os.sep):
                found.append(int(entry.name))
        return found

    def _cwd_lsof(self, root: str) -> list[int]:
        found: list[int] = []
        pid = 0
        for line in self._ask(("lsof", "-a", "-d", "cwd", "-Fpn")).splitlines():
            if line.startswith("p") and line[1:].isdigit():
                pid = int(line[1:])
            elif line.startswith("n") and pid and (line[1:] == root or line[1:].startswith(root + os.sep)):
                found.append(pid)
        return found

    def _file(self, slot: Path) -> Path:
        return slot.parent / f"{slot.name}.writers"

    def _born(self, pid: int) -> str:
        text = " ".join(self._ask(("ps", "-o", "lstart=", "-p", str(pid))).split())
        if not text:
            return ""
        try:
            return str(calendar.timegm(time.strptime(text, _LSTART)))
        except ValueError:
            return text.replace(" ", "_")

    def _boot(self) -> str:
        if self._boot_known:
            return self._boot_known[0]
        found = ""
        try:
            found = self._boot_id.read_text(encoding="utf-8").strip()
        except OSError:
            for program in _SYSCTL:
                seen = re.search(r"sec = (\d+)", self._ask((program, "-n", "kern.boottime")))
                if seen:
                    found = seen.group(1)
                    break
        if not found:
            return _UNKNOWN
        self._boot_known.append(found)
        return found

    def _write(self, slot: Path, rows: list[tuple[int, str]]) -> None:
        target = self._file(slot)
        scratch = target.with_name(f"{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        scratch.write_text("".join(f"{pid} {self._boot()} {born}\n" for pid, born in rows), encoding="utf-8")
        scratch.replace(target)

    @contextlib.contextmanager
    def _exclusive(self, slot: Path) -> Generator[None]:
        with self._threads, self._file(slot).with_name(f"{self._file(slot).name}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)


def _same_boot(noted: str, now: str) -> bool:
    return noted == now or _UNKNOWN in {noted, now} or noted == "-"
