from __future__ import annotations

import contextlib
import fcntl
import json
import os
import threading
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self

from stream_proc import alive, proc_start

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

_READ_BYTES = 65536
_POLL = 0.05


@dataclass(frozen=True)
class Holder:
    pid: int
    created: float = 0.0
    label: str | None = None
    meta: dict[str, object] = field(default_factory=dict[str, object])
    start: str | None = None
    ns: str | None = None


def pid_namespace() -> str | None:
    """The pid namespace this process is in, as a record can name it; None where the OS has none."""
    try:
        return os.readlink("/proc/self/ns/pid")
    except OSError:
        return None


def holder_alive(who: Holder) -> bool:
    """Whether the recorded holder is still running, as far as this process can tell.

    A holder recorded from another pid namespace (a sandboxed gate) wrote a pid that means nothing here: that number may name
    some unrelated process, or none. The flock is the authority for such a holder, so it is never judged gone by its pid.
    """
    mine = pid_namespace()
    if who.ns is not None and mine is not None and who.ns != mine:
        return True
    return alive(who.pid, who.start)


@dataclass(frozen=True)
class Waiting:
    path: Path
    elapsed: float
    holder: Holder | None


class LockHeldError(Exception):
    def __init__(self, path: Path, pid: int | None, holder: Holder | None = None) -> None:
        self.path = path
        self.pid = pid
        self.holder = holder
        if pid is not None and holder is not None and not holder_alive(holder):
            super().__init__(f"{path} is locked: held by an inherited descriptor; recorded holder pid {pid} is gone")
            return
        who = f"pid {pid}" if pid is not None else "an unknown process"
        super().__init__(f"{path} is locked by another process ({who})")


@dataclass
class _Held:
    fd: int
    reentrant: bool
    count: int = 0


_REGISTRY: dict[Path, _Held] = {}
_REGISTRY_LOCK = threading.Lock()


def held() -> frozenset[Path]:
    with _REGISTRY_LOCK:
        return frozenset(_REGISTRY)


def holder(path: Path) -> Holder | None:
    for _ in range(3):
        try:
            raw = path.read_bytes()[:_READ_BYTES]
        except OSError:
            return None
        parsed = _parse(raw)
        if parsed is not None:
            return parsed
        time.sleep(0.005)
    return None


@dataclass(frozen=True)
class Probe:
    held: bool
    holder: Holder | None = None


def probe(path: Path) -> Probe:
    try:
        fd = os.open(path, os.O_RDONLY)
    except FileNotFoundError:
        return Probe(held=False)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return Probe(held=True, holder=_parse(os.pread(fd, _READ_BYTES, 0)))
        return Probe(held=False)
    finally:
        os.close(fd)


@dataclass
class ProcessLock:
    path: Path
    _released: bool = field(default=False, repr=False)

    @classmethod
    def acquire(
        cls,
        path: Path,
        *,
        timeout: float | None = 0.0,
        on_wait: Callable[[Waiting], None] | None = None,
        label: str | None = None,
        meta: Mapping[str, object] | None = None,
        break_stale: bool = False,
        create_parent: bool = True,
    ) -> ProcessLock:
        return cls._take(
            path,
            reentrant=True,
            timeout=timeout,
            on_wait=on_wait,
            label=label,
            meta=meta,
            break_stale=break_stale,
            create_parent=create_parent,
        )

    @classmethod
    def acquire_exclusive(
        cls,
        path: Path,
        *,
        timeout: float | None = 0.0,
        on_wait: Callable[[Waiting], None] | None = None,
        label: str | None = None,
        meta: Mapping[str, object] | None = None,
        break_stale: bool = False,
        create_parent: bool = True,
    ) -> ProcessLock:
        return cls._take(
            path,
            reentrant=False,
            timeout=timeout,
            on_wait=on_wait,
            label=label,
            meta=meta,
            break_stale=break_stale,
            create_parent=create_parent,
        )

    @classmethod
    def _take(
        cls,
        path: Path,
        *,
        reentrant: bool,
        timeout: float | None,
        on_wait: Callable[[Waiting], None] | None,
        label: str | None,
        meta: Mapping[str, object] | None,
        break_stale: bool,
        create_parent: bool,
    ) -> ProcessLock:
        key = path.resolve()
        record: dict[str, object] = {"label": label, "meta": dict(meta or {})}
        json.dumps(record)
        began = time.monotonic()
        while True:
            seen = _try(key, record, reentrant=reentrant, break_stale=break_stale, create_parent=create_parent)
            if seen is None:
                return cls(path=key)
            elapsed = time.monotonic() - began
            if timeout is not None and elapsed >= timeout:
                raise LockHeldError(key, seen.holder.pid if seen.holder else None, seen.holder)
            if on_wait is not None:
                on_wait(Waiting(key, elapsed, seen.holder))
            time.sleep(_POLL if timeout is None else max(0.0, min(_POLL, timeout - elapsed)))

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        with _REGISTRY_LOCK:
            entry = _REGISTRY.get(self.path)
            if entry is None:
                return
            entry.count -= 1
            if entry.count == 0:
                del _REGISTRY[self.path]
                os.close(entry.fd)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


@dataclass(frozen=True)
class _Refused:
    holder: Holder | None
    stale: bool = False


def _try(key: Path, record: dict[str, object], *, reentrant: bool, break_stale: bool, create_parent: bool) -> _Refused | None:
    refused = _try_once(key, record, reentrant=reentrant, break_stale=break_stale, create_parent=create_parent)
    if refused is not None and refused.stale:
        return _try_once(key, record, reentrant=reentrant, break_stale=False, create_parent=create_parent)
    return refused


def _try_once(key: Path, record: dict[str, object], *, reentrant: bool, break_stale: bool, create_parent: bool) -> _Refused | None:
    with _REGISTRY_LOCK:
        entry = _REGISTRY.get(key)
        if entry is not None:
            if entry.reentrant and reentrant:
                entry.count += 1
                return None
            return _Refused(holder(key))
        if create_parent:
            key.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(key, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                seen = _parse(os.pread(fd, _READ_BYTES, 0))
                if break_stale and seen is not None and not holder_alive(seen) and _unlink_if_same(key, fd):
                    return _Refused(seen, stale=True)
                return _Refused(seen)
            _write(fd, record)
            _REGISTRY[key] = _Held(fd=fd, reentrant=reentrant, count=1)
        finally:
            owner = _REGISTRY.get(key)
            if owner is None or owner.fd != fd:
                os.close(fd)
        return None


def _unlink_if_same(key: Path, fd: int) -> bool:
    removed = False
    with contextlib.suppress(FileNotFoundError):
        if key.stat().st_ino == os.fstat(fd).st_ino:
            key.unlink()
            removed = True
    return removed


def _write(fd: int, record: dict[str, object]) -> None:
    body = {"pid": os.getpid(), "created": time.time(), **record}
    if (token := proc_start(os.getpid())) is not None:
        body["start"] = token
    if (namespace := pid_namespace()) is not None:
        body["ns"] = namespace
    data = json.dumps(body).encode()
    os.pwrite(fd, data, 0)
    os.ftruncate(fd, len(data))


def _parse(raw: bytes) -> Holder | None:
    text = raw.decode(errors="replace").strip()  # lossy-ok: parse
    if not text:
        return None
    if text.isdigit():
        return Holder(pid=int(text))
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("pid"), int):
        return None
    created, label, meta, start = data.get("created"), data.get("label"), data.get("meta"), data.get("start")
    ns = data.get("ns")
    return Holder(
        pid=data["pid"],
        created=float(created) if isinstance(created, int | float) else 0.0,
        label=label if isinstance(label, str) else None,
        meta={str(k): v for k, v in meta.items()} if isinstance(meta, dict) else {},
        start=start if isinstance(start, str) else None,
        ns=ns if isinstance(ns, str) else None,
    )


__all__ = ["Holder", "LockHeldError", "Probe", "ProcessLock", "Waiting", "held", "holder", "holder_alive", "pid_namespace", "probe"]
