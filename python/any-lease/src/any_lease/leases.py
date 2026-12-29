from __future__ import annotations

import asyncio
import contextlib
import os
import re
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self, cast

import process_lock

from any_lease._keyfile import keyfile

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
_POLL = 0.5


@dataclass(frozen=True)
class OwnLimit:
    units: int


@dataclass(frozen=True)
class Occupant:
    slot: int
    holder: process_lock.Holder | None


@dataclass(frozen=True)
class Waiting:
    name: str
    limit: int
    elapsed: float
    occupants: tuple[Occupant, ...]


class AnyLeaseError(Exception):
    pass


class LeaseTimeoutError(AnyLeaseError):
    def __init__(self, name: str, limit: int, occupants: tuple[Occupant, ...]) -> None:
        self.name = name
        self.limit = limit
        self.occupants = occupants
        super().__init__(f"all {limit} unit(s) of {name!r} are taken")


class LeaseCancelledError(AnyLeaseError):
    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(f"waiting for {name!r} was cancelled")


@dataclass
class Held:
    name: str
    slot: int
    waited: float
    _lock: process_lock.ProcessLock = field(repr=False)

    def release(self) -> None:
        self._lock.release()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


@dataclass
class HeldAll:
    held: tuple[Held, ...]
    waited: float

    def release(self) -> None:
        for one in reversed(self.held):
            one.release()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


class Leases:
    def __init__(self, root: Path) -> None:
        self.root = root

    def acquire(
        self,
        name: str,
        limit: int | OwnLimit | None = None,
        *,
        timeout: float | None = None,
        cancel: threading.Event | None = None,
        label: str | None = None,
        meta: Mapping[str, object] | None = None,
        on_wait: Callable[[Waiting], None] | None = None,
        poll: float = _POLL,
    ) -> Held:
        units = self._units(name, limit)
        began, queued = time.monotonic(), False
        while True:
            if cancel is not None and cancel.is_set():
                raise LeaseCancelledError(name)
            for slot in range(units):
                lock = self._take(name, slot, label, meta)
                if lock is not None:
                    return Held(name, slot, time.monotonic() - began if queued else 0.0, lock)
            queued = True
            elapsed = time.monotonic() - began
            occupants = self.holders(name, OwnLimit(units))
            if timeout is not None and elapsed >= timeout:
                raise LeaseTimeoutError(name, units, occupants)
            if on_wait is not None:
                on_wait(Waiting(name, units, elapsed, occupants))
            pause = poll if timeout is None else max(0.0, min(poll, timeout - elapsed))
            (threading.Event() if cancel is None else cancel).wait(pause)

    async def aacquire(
        self,
        name: str,
        limit: int | OwnLimit | None = None,
        *,
        timeout: float | None = None,  # noqa: ASYNC109
        label: str | None = None,
        meta: Mapping[str, object] | None = None,
        on_wait: Callable[[Waiting], None] | None = None,
        poll: float = _POLL,
    ) -> Held:
        units = self._units(name, limit)
        began, queued = time.monotonic(), False
        while True:
            for slot in range(units):
                lock = self._take(name, slot, label, meta)
                if lock is not None:
                    return Held(name, slot, time.monotonic() - began if queued else 0.0, lock)
            queued = True
            elapsed = time.monotonic() - began
            occupants = self.holders(name, OwnLimit(units))
            if timeout is not None and elapsed >= timeout:
                raise LeaseTimeoutError(name, units, occupants)
            if on_wait is not None:
                on_wait(Waiting(name, units, elapsed, occupants))
            await asyncio.sleep(poll if timeout is None else max(0.0, min(poll, timeout - elapsed)))

    def try_claim(self, key: str, *, label: str | None = None, meta: Mapping[str, object] | None = None) -> Held | None:
        lock = self._take_path(self.root / "claims" / f"{keyfile(key)}.lock", label, {**(meta or {}), "name": key, "slot": 0})
        return None if lock is None else Held(key, 0, 0.0, lock)

    def probe_claim(self, key: str) -> process_lock.Probe:
        return process_lock.probe(self.root / "claims" / f"{keyfile(key)}.lock")

    def acquire_all(
        self,
        wants: _Wants,
        *,
        timeout: float | None = None,
        cancel: threading.Event | None = None,
        label: str | None = None,
        meta: Mapping[str, object] | None = None,
        on_wait: Callable[[Waiting], None] | None = None,
        poll: float = _POLL,
    ) -> HeldAll:
        pairs = sorted(_pairs(wants))
        end = None if timeout is None else time.monotonic() + timeout
        with contextlib.ExitStack() as stack:
            won: list[Held] = []
            for name, limit in pairs:
                left = None if end is None else max(0.0, end - time.monotonic())
                one = self.acquire(name, limit, timeout=left, cancel=cancel, label=label, meta=meta, on_wait=on_wait, poll=poll)
                stack.callback(one.release)
                won.append(one)
            stack.pop_all()
        return HeldAll(tuple(won), sum(one.waited for one in won))

    def declare(self, name: str, limit: int | None = None) -> int:
        _check(name, limit)
        path = self.root / f"{name}.limit"
        known = _read_limit(path)
        if known is None and limit is not None:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.root / f".{name}.limit.{os.getpid()}.{threading.get_ident()}"
            tmp.write_text(str(limit), encoding="utf-8")
            try:
                os.link(tmp, path)
            except FileExistsError:
                pass
            finally:
                tmp.unlink(missing_ok=True)
            known = _read_limit(path)
        if known is None:
            msg = f"{name!r} has no declared limit; pass limit= or declare() it"
            raise ValueError(msg)
        if limit is not None and limit != known:
            msg = f"{name!r} is declared with limit {known}, not {limit}"
            raise ValueError(msg)
        return known

    def holders(self, name: str, limit: int | OwnLimit | None = None) -> tuple[Occupant, ...]:
        out: list[Occupant] = []
        for slot in range(self._units(name, limit)):
            path = self._path(name, slot)
            if _is_held(path):
                out.append(Occupant(slot, process_lock.holder(path)))
        return tuple(out)

    def _units(self, name: str, limit: int | OwnLimit | None) -> int:
        if isinstance(limit, OwnLimit):
            _check(name, limit.units)
            return limit.units
        return self.declare(name, limit)

    def _path(self, name: str, slot: int) -> Path:
        return self.root / f"{name}-{slot}.lock"

    def _take(self, name: str, slot: int, label: str | None, meta: Mapping[str, object] | None) -> process_lock.ProcessLock | None:
        return self._take_path(self._path(name, slot), label, {**(meta or {}), "name": name, "slot": slot})

    @staticmethod
    def _take_path(path: Path, label: str | None, meta: Mapping[str, object]) -> process_lock.ProcessLock | None:
        try:
            return process_lock.ProcessLock.acquire_exclusive(path, timeout=0, label=label, meta=meta)
        except process_lock.LockHeldError:
            return None


type _Wants = Mapping[str, int | None] | Iterable[str | tuple[str, int | None]]


def _pairs(wants: _Wants) -> list[tuple[str, int | None]]:
    if isinstance(wants, Mapping):
        return list(cast("Mapping[str, int | None]", wants).items())
    return [(w, None) if isinstance(w, str) else (w[0], w[1]) for w in wants]


def _check(name: str, limit: int | None) -> None:
    if not _NAME.fullmatch(name):
        msg = f"resource name {name!r} must match {_NAME.pattern}"
        raise ValueError(msg)
    if limit is not None and limit < 1:
        msg = f"limit must be at least 1, got {limit}"
        raise ValueError(msg)


def _read_limit(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _is_held(path: Path) -> bool:
    try:
        return process_lock.probe(path).held
    except OSError:
        return False


__all__ = ["Held", "HeldAll", "LeaseCancelledError", "LeaseTimeoutError", "Leases", "Occupant", "Waiting"]
