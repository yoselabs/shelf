"""One process owns a path: an exclusive ``flock``, held until the process lets go.

- **Exclusive.** A second process asking for the lock is refused at once
  (:class:`LockHeldError`), or waits up to ``timeout`` seconds, calling ``on_wait`` as it does.
- **Released by the kernel.** A ``flock`` dies with its holder, ``kill -9`` included.
- **A structured holder record.** The lock file holds one JSON record (pid, created timestamp, free-form ``label``
  and ``meta``, and the holder's process start token), readable by
  :func:`holder` without taking the lock. Informational only; no host name.
- **Never broken by default.** A lock the kernel says is held is not taken over. If the recorded pid is
  gone, a forked child kept the descriptor; the error says so and the caller decides.
- **Stale-holder break, opt-in** (``break_stale=True``). When the recorded holder (pid and start token) is
  dead, the lock file is replaced by a fresh one and locked; the orphaned descriptor holds the old file.
  A live holder is never broken. A record that is absent or unreadable is not proof of death.
- **Re-entrant within a process** by default: two handles on one descriptor, released at the
  last :meth:`ProcessLock.release`. ``acquire_exclusive`` makes a second acquire of the same
  path in this process wait or fail like any other holder. Not ``lockf``: a POSIX record lock
  is dropped when *any* descriptor on the file closes.
- **Probe without taking.** :func:`probe` says whether a path is held now, and by whom, with no lock taken.
- **Not inherited.** The descriptor is non-inheritable (PEP 446), so a child does not keep the lock.
"""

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
    """The record a holder wrote into its lock file."""

    pid: int
    created: float = 0.0
    label: str | None = None
    meta: dict[str, object] = field(default_factory=dict[str, object])
    start: str | None = None  # the holder's process start token; None in a record an older version wrote


@dataclass(frozen=True)
class Waiting:
    """What ``on_wait`` is told on each poll: how long, and who holds the lock (when readable)."""

    path: Path
    elapsed: float
    holder: Holder | None


class LockHeldError(Exception):
    """Another holder owns :attr:`path` (:attr:`pid` when its record names one) past the timeout."""

    def __init__(self, path: Path, pid: int | None, holder: Holder | None = None) -> None:
        self.path = path
        self.pid = pid
        self.holder = holder
        if pid is not None and holder is not None and not alive(pid, holder.start):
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
    """The resolved lock-file paths this process holds now."""
    with _REGISTRY_LOCK:
        return frozenset(_REGISTRY)


def holder(path: Path) -> Holder | None:
    """The holder record in ``path``, read without taking the lock; None when absent or unreadable.

    It says who wrote the record last, not that they still hold the lock.
    """
    for _ in range(3):  # a writer may be mid-update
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
    """What :func:`probe` saw: whether the path is locked now, and the record its holder wrote."""

    held: bool
    holder: Holder | None = None  # only while held; None: held but no record yet (or an unreadable one)


def probe(path: Path) -> Probe:
    """Whether ``path`` is locked now, by this process or another, and who by. Takes nothing, creates nothing.

    A shared non-blocking ``flock`` on a separate descriptor, dropped at once: a missing file is not held. Where this process
    holds the path, a descriptor of its own still sees it held. The probe can make an acquirer that asks in that same instant
    miss once (``timeout=0``); waiters retry on their next poll. Any OS error other than a missing file is raised: an
    unreadable lock is unknown, not free.
    """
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
        os.close(fd)  # closing drops a probe lock too


@dataclass
class ProcessLock:
    """One handle on this process's lock of :attr:`path`. :meth:`release` is idempotent."""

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
        """Lock ``path`` for this process; a second acquire in this process shares the lock (re-entrant).

        ``timeout`` is seconds to wait (0: refuse at once, None: wait forever); on expiry raise
        :class:`LockHeldError`. ``on_wait`` is called on every poll while waiting.
        ``break_stale``: take a lock whose recorded holder is dead (see the module docstring).
        ``create_parent=False``: never create parent folders; a missing parent raises
        :class:`FileNotFoundError` naming the lock path, without waiting.
        """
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
        """:meth:`acquire` that is not re-entrant: a second acquire of ``path`` in this process waits or raises
        :class:`LockHeldError` (pid = own), like any other holder. Re-entry needs both acquirers re-entrant."""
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
        json.dumps(record)  # refuse an unserializable record before taking anything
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
        """Give up this handle; the lock goes when the process's last handle does."""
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
                os.close(entry.fd)  # closing the descriptor drops the flock

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


@dataclass(frozen=True)
class _Refused:
    holder: Holder | None
    stale: bool = False  # the holder was dead and the lock file was replaced: try again


def _try(key: Path, record: dict[str, object], *, reentrant: bool, break_stale: bool, create_parent: bool) -> _Refused | None:
    """One attempt: None when this process now holds ``key``, else who refused."""
    refused = _try_once(key, record, reentrant=reentrant, break_stale=break_stale, create_parent=create_parent)
    if refused is not None and refused.stale:
        return _try_once(key, record, reentrant=reentrant, break_stale=False, create_parent=create_parent)  # the path is a fresh file now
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
        fd = os.open(key, os.O_RDWR | os.O_CREAT, 0o600)  # non-inheritable (PEP 446)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                seen = _parse(os.pread(fd, _READ_BYTES, 0))
                if break_stale and seen is not None and not alive(seen.pid, seen.start) and _unlink_if_same(key, fd):
                    return _Refused(seen, stale=True)
                return _Refused(seen)
            _write(fd, record)
            _REGISTRY[key] = _Held(fd=fd, reentrant=reentrant, count=1)
        finally:
            # The registry is the ownership handoff; every earlier exit still owns fd here.
            owner = _REGISTRY.get(key)
            if owner is None or owner.fd != fd:
                os.close(fd)
        return None


def _unlink_if_same(key: Path, fd: int) -> bool:
    """Remove ``key`` only while it is still the file ``fd`` opened (a racing breaker may have replaced it)."""
    removed = False
    with contextlib.suppress(FileNotFoundError):  # a racing breaker already removed it: not ours to unlink
        if key.stat().st_ino == os.fstat(fd).st_ino:
            key.unlink()
            removed = True
    return removed


def _write(fd: int, record: dict[str, object]) -> None:
    body = {"pid": os.getpid(), "created": time.time(), **record}
    if (token := proc_start(os.getpid())) is not None:
        body["start"] = token  # last, so every older key keeps its place; absent where the OS has no process table
    data = json.dumps(body).encode()
    os.pwrite(fd, data, 0)
    os.ftruncate(fd, len(data))


def _parse(raw: bytes) -> Holder | None:
    text = raw.decode(errors="replace").strip()  # lossy-ok: parse: a corrupt lock file reads as no holder, never stored
    if not text:
        return None
    if text.isdigit():  # v0.1 wrote the bare pid
        return Holder(pid=int(text))
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("pid"), int):
        return None
    created, label, meta, start = data.get("created"), data.get("label"), data.get("meta"), data.get("start")
    return Holder(
        pid=data["pid"],
        created=float(created) if isinstance(created, int | float) else 0.0,
        label=label if isinstance(label, str) else None,
        meta={str(k): v for k, v in meta.items()} if isinstance(meta, dict) else {},
        start=start if isinstance(start, str) else None,
    )


__all__ = ["Holder", "LockHeldError", "Probe", "ProcessLock", "Waiting", "held", "holder", "probe"]
