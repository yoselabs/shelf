from __future__ import annotations

import contextlib
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


class State(StrEnum):
    idle = "idle"
    starting = "starting"
    up = "up"
    unresponsive = "unresponsive"
    down = "down"
    terminal = "terminal"
    stopping = "stopping"


@dataclass(frozen=True)
class Health:
    status: str
    version: str | None = None
    reason: str | None = None


class Child(Protocol):
    def poll(self) -> int | None: ...
    def terminate(self) -> None: ...
    def kill(self) -> None: ...
    def wait(self, timeout: float | None = ...) -> int: ...


def _exited(code: int) -> Health:
    return Health("down", reason=f"child exited (code {code})")


class Supervisor:
    def __init__(
        self,
        spawn: Callable[[], Child],
        probe: Callable[[], Health],
        *,
        classify_exit: Callable[[int], Health] = _exited,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        startup_timeout: float = 30.0,
        poll_interval: float = 0.5,
        restart_budget: int = 5,
        restart_window: float = 60.0,
        restart_base: float = 1.0,
        restart_cap: float = 30.0,
    ) -> None:
        self._spawn = spawn
        self._probe = probe
        self._classify_exit = classify_exit
        self._sleep = sleep
        self._clock = clock
        self.startup_timeout = startup_timeout
        self.poll_interval = poll_interval
        self.restart_budget = restart_budget
        self.restart_window = restart_window
        self.restart_base = restart_base
        self.restart_cap = restart_cap

        self.state = State.idle
        self.terminal: str | None = None
        self.reason: str | None = None
        self.version: str | None = None
        self._proc: Child | None = None
        self._restart_times: list[float] = []
        self._backoff_until: float = 0.0

    def start(self) -> State:
        if self.state in (State.up, State.starting) or (self._proc is not None and self._proc.poll() is None):
            return self.state
        self.state = State.starting
        self.terminal = None
        self.reason = None
        try:
            proc = self._spawn()
        except Exception as exc:  # noqa: BLE001
            return self._settle_down(f"spawn failed: {exc}")
        self._proc = proc

        deadline = self._clock() + self.startup_timeout
        while self._clock() < deadline:
            code = proc.poll()
            if code is not None:
                self._apply(self._classify_exit(code))
                return self.state
            health = self._probe()
            if health.status != "down":
                self._apply(health)
                return self.state
            self._sleep(self.poll_interval)

        proc.terminate()
        return self._settle_down("startup timed out")

    def stop(self, timeout: float = 10.0) -> State:
        proc = self._proc
        if proc is None:
            self.state = State.idle
            return self.state
        self.state = State.stopping
        proc.terminate()
        try:
            proc.wait(timeout)
        except Exception:  # noqa: BLE001
            proc.kill()
        self._proc = None
        self.terminal = None
        self.reason = None
        self.version = None
        self.state = State.idle
        return self.state

    def restart(self) -> State:
        self.stop()
        return self.start()

    def poll_once(self) -> Health:
        proc = self._proc
        if proc is None:
            return self._apply(Health("down", reason="not started"))
        code = proc.poll()
        if code is not None:
            return self._apply(self._classify_exit(code))
        health = self._probe()
        if health.status == "down":
            self.state = State.unresponsive
            self.terminal = None
            self.reason = health.reason
            return health
        return self._apply(health)

    def supervise(self) -> State:
        if self.state in (State.terminal, State.stopping, State.idle):
            return self.state
        health = self.poll_once()
        if health.status == "up":
            self._restart_times.clear()
            self._backoff_until = 0.0
            return self.state
        if self.state in (State.terminal, State.unresponsive, State.starting):
            return self.state
        now = self._clock()
        if now < self._backoff_until:
            return self.state
        self._restart_times = [t for t in self._restart_times if now - t < self.restart_window]
        if len(self._restart_times) >= self.restart_budget:
            return self._settle_down(f"restart budget exhausted: {len(self._restart_times)} in {self.restart_window:g}s")
        self._restart_times.append(now)
        self._backoff_until = now + min(self.restart_base * 2.0 ** (len(self._restart_times) - 1), self.restart_cap)
        self.start()
        return self.state

    def _apply(self, health: Health) -> Health:
        if health.status == "up":
            self.state, self.terminal = State.up, None
        elif health.status == "starting":
            self.state, self.terminal = State.starting, None
        elif health.status == "down":
            self.state, self.terminal = State.down, None
        else:
            self.state, self.terminal = State.terminal, health.status
        self.version = health.version if health.version is not None else self.version
        self.reason = health.reason
        return health

    def _settle_down(self, reason: str) -> State:
        self.reason = reason
        self.terminal = None
        self.state = State.down
        return self.state


def rotate_log(path: Path, keep: int = 2) -> None:
    claimed = path.with_name(f"{path.name}.rotating")
    try:
        path.rename(claimed)
    except FileNotFoundError:
        return
    path.with_name(f"{path.name}.{keep}").unlink(missing_ok=True)
    for i in range(keep - 1, 0, -1):
        with contextlib.suppress(FileNotFoundError):
            path.with_name(f"{path.name}.{i}").rename(path.with_name(f"{path.name}.{i + 1}"))
    claimed.rename(path.with_name(f"{path.name}.1"))


__all__ = ["Child", "Health", "State", "Supervisor", "rotate_log"]
