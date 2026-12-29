from __future__ import annotations

import ctypes
import errno
import functools
import sys
from typing import Literal
from uuid import UUID

from stream_proc.procfs import Proc, signal0

PROC_ALL_PIDS = 1
PROC_PIDTBSDINFO = 3
PROC_PIDTASKINFO = 4
SZOMB = 5
MAXCOMLEN = 16


class ProcBsdInfo(ctypes.Structure):
    _fields_ = (
        ("pbi_flags", ctypes.c_uint32),
        ("pbi_status", ctypes.c_uint32),
        ("pbi_xstatus", ctypes.c_uint32),
        ("pbi_pid", ctypes.c_uint32),
        ("pbi_ppid", ctypes.c_uint32),
        ("pbi_uid", ctypes.c_uint32),
        ("pbi_gid", ctypes.c_uint32),
        ("pbi_ruid", ctypes.c_uint32),
        ("pbi_rgid", ctypes.c_uint32),
        ("pbi_svuid", ctypes.c_uint32),
        ("pbi_svgid", ctypes.c_uint32),
        ("rfu_1", ctypes.c_uint32),
        ("pbi_comm", ctypes.c_char * MAXCOMLEN),
        ("pbi_name", ctypes.c_char * (2 * MAXCOMLEN)),
        ("pbi_nfiles", ctypes.c_uint32),
        ("pbi_pgid", ctypes.c_uint32),
        ("pbi_pjobc", ctypes.c_uint32),
        ("e_tdev", ctypes.c_uint32),
        ("e_tpgid", ctypes.c_uint32),
        ("pbi_nice", ctypes.c_int32),
        ("pbi_start_tvsec", ctypes.c_uint64),
        ("pbi_start_tvusec", ctypes.c_uint64),
    )


class ProcTaskInfo(ctypes.Structure):
    _fields_ = (
        ("pti_virtual_size", ctypes.c_uint64),
        ("pti_resident_size", ctypes.c_uint64),
        ("pti_total_user", ctypes.c_uint64),
        ("pti_total_system", ctypes.c_uint64),
        ("pti_threads_user", ctypes.c_uint64),
        ("pti_threads_system", ctypes.c_uint64),
        ("pti_policy", ctypes.c_int32),
        ("pti_faults", ctypes.c_int32),
        ("pti_pageins", ctypes.c_int32),
        ("pti_cow_faults", ctypes.c_int32),
        ("pti_messages_sent", ctypes.c_int32),
        ("pti_messages_received", ctypes.c_int32),
        ("pti_syscalls_mach", ctypes.c_int32),
        ("pti_syscalls_unix", ctypes.c_int32),
        ("pti_csw", ctypes.c_int32),
        ("pti_threadnum", ctypes.c_int32),
        ("pti_numrunning", ctypes.c_int32),
        ("pti_priority", ctypes.c_int32),
    )


class TimebaseInfo(ctypes.Structure):
    _fields_ = (("mul", ctypes.c_uint32), ("div", ctypes.c_uint32))


@functools.cache
def _lib() -> ctypes.CDLL | None:
    if sys.platform != "darwin":
        return None
    return _load_libs(("libproc.dylib", "/usr/lib/libSystem.B.dylib"))


def _load_libs(names: tuple[str, ...]) -> ctypes.CDLL | None:
    for name in names:
        try:
            lib = ctypes.CDLL(name, use_errno=True)
            lib.proc_listpids.argtypes = (ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_int)
            lib.proc_listpids.restype = ctypes.c_int
            lib.proc_listchildpids.argtypes = (ctypes.c_int, ctypes.c_void_p, ctypes.c_int)
            lib.proc_listchildpids.restype = ctypes.c_int
            lib.proc_pidinfo.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int)
            lib.proc_pidinfo.restype = ctypes.c_int
            lib.mach_timebase_info.argtypes = (ctypes.POINTER(TimebaseInfo),)
            lib.mach_timebase_info.restype = ctypes.c_int
        except (OSError, AttributeError):
            continue
        else:
            return lib
    return None


@functools.cache
def _timebase() -> tuple[int, int]:
    lib = _lib()
    info = TimebaseInfo()
    if lib is not None and lib.mach_timebase_info(ctypes.byref(info)) == 0 and info.mul and info.div:
        return info.mul, info.div
    return 1, 1


def has_table() -> bool:
    return _lib() is not None


def _inspect_bsdinfo(pid: int) -> ProcBsdInfo | Literal["gone", "unknown"]:
    lib = _lib()
    if lib is None or pid <= 0:
        return "unknown"
    info = ProcBsdInfo()
    ctypes.set_errno(0)
    got = lib.proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, ctypes.byref(info), ctypes.sizeof(info))
    if got == ctypes.sizeof(info) and info.pbi_pid == pid:
        return info
    return "gone" if ctypes.get_errno() == errno.ESRCH else "unknown"


def _bsdinfo(pid: int) -> ProcBsdInfo | None:
    info = _inspect_bsdinfo(pid)
    return info if isinstance(info, ProcBsdInfo) else None


def _task(pid: int) -> tuple[float, int]:
    lib = _lib()
    if lib is None:
        return 0.0, 0
    task = ProcTaskInfo()
    if lib.proc_pidinfo(pid, PROC_PIDTASKINFO, 0, ctypes.byref(task), ctypes.sizeof(task)) != ctypes.sizeof(task):
        return 0.0, 0
    mul, div = _timebase()
    ticks: int = task.pti_total_user + task.pti_total_system
    return ticks * mul / div / 1e9, int(task.pti_resident_size)


def _token(info: ProcBsdInfo) -> str:
    return f"{info.pbi_start_tvsec}.{info.pbi_start_tvusec:06d}"


def inspect(pid: int) -> Proc | Literal["gone", "unknown"]:
    info = _inspect_bsdinfo(pid)
    if isinstance(info, str):
        return info
    state = "Z" if info.pbi_status == SZOMB else "R"
    cmd = (info.pbi_comm or info.pbi_name).decode("utf-8", errors="replace")  # lossy-ok: display
    cpu_s, rss = _task(pid)
    return Proc(pid, info.pbi_ppid, info.pbi_pgid, 0, _token(info), state, cpu_s, cmd, info.pbi_uid, rss)


def boot_id() -> str | None:
    if _lib() is None:
        return None
    try:
        query = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True).sysctlbyname
        query.argtypes = (ctypes.c_char_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t)
        query.restype = ctypes.c_int
        buf = ctypes.create_string_buffer(37)
        size = ctypes.c_size_t(len(buf))
        if query(b"kern.bootsessionuuid", buf, ctypes.byref(size), None, 0) != 0 or size.value != len(buf):
            return None
        return str(UUID(buf.value.decode("ascii")))
    except (OSError, ValueError, AttributeError):
        return None


def read(pid: int) -> Proc | None:
    row = inspect(pid)
    return row if isinstance(row, Proc) else None


def all_pids() -> list[int]:
    lib = _lib()
    if lib is None:
        return []
    for _ in range(4):
        size = lib.proc_listpids(PROC_ALL_PIDS, 0, None, 0)
        if size <= 0:
            return []
        buf = (ctypes.c_int * (size // ctypes.sizeof(ctypes.c_int) + 64))()
        got = lib.proc_listpids(PROC_ALL_PIDS, 0, buf, ctypes.sizeof(buf))
        if 0 < got < ctypes.sizeof(buf):
            return [p for p in buf[: got // ctypes.sizeof(ctypes.c_int)] if p > 0]
    return []


def child_pids(pid: int) -> list[int]:
    lib = _lib()
    if lib is None or pid <= 0:
        return []
    cap = 64
    while True:
        buf = (ctypes.c_int * cap)()
        got = lib.proc_listchildpids(pid, buf, ctypes.sizeof(buf))
        if got < 0:
            return []
        kids = [p for p in buf if p > 0]
        if len(kids) < cap or cap >= 65536:
            return kids
        cap *= 4


def table() -> dict[int, Proc]:
    rows: dict[int, Proc] = {}
    for pid in all_pids():
        if (row := read(pid)) is not None:
            rows[pid] = row
    return rows


def descendants(root: int) -> list[Proc]:
    found: list[Proc] = []
    seen = {root}
    todo = [root]
    while todo:
        for pid in child_pids(todo.pop(0)):
            if pid not in seen:
                seen.add(pid)
                todo.append(pid)
                if (row := read(pid)) is not None:
                    found.append(row)
    return found


def proc_start(pid: int | None) -> str | None:
    info = _bsdinfo(pid) if pid else None
    return None if info is None or info.pbi_status == SZOMB else _token(info)


def alive(pid: int | None, start: str | None = None) -> bool:
    if not pid:
        return False
    if has_table():
        token = proc_start(pid)
        return token is not None and (not start or token == start)
    return signal0(pid)
