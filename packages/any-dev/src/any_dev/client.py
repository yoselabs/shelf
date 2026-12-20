"""The verbs of a session, as seen from outside the supervisor: ``up``, ``stop``, ``restart``, ``status``. None of them holds a socket."""

from __future__ import annotations

import os
import signal
import sys
import time
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from child_env import build_env
from process_lock import probe
from stream_proc import alive, spawn_detached, stop_pid

from any_dev import index, requests
from any_dev.errors import DevError
from any_dev.layout import Layout, tail_lines
from any_dev.orphans import reap_orphans
from any_dev.ready import port_of, probe_ready
from any_dev.record import STARTING, UP, Record, Row, read_record
from any_dev.spec import BEFORE_TIMEOUT, IDLE_S, SPEC_PATH, load_spec

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from process_lock import Holder
    from stream_proc import Detached

LOG_LINES = 15
_WAIT = 0.05
_STOP_WAIT = 30.0
_RESTART_WAIT = 180.0


class SessionError(DevError):
    """A verb could not do what it was asked; the message says why."""


@dataclass(frozen=True)
class Status:
    """One worktree's session now: ``live`` is a held lock whose holder wrote ``record``; ``services`` carry a live readiness probe."""

    layout: Layout
    live: bool
    record: Record | None
    services: tuple[Row, ...]
    index_problem: str | None = None  # set by `up` when the session could not be put in the user's index

    @property
    def ok(self) -> bool:
        """A live session with every service answering its readiness path."""
        return self.live and self.record is not None and self.record.state == UP and all(row.state == "up" for row in self.services)


def status(root: Path) -> Status:
    """The session of worktree ``root``; asking counts as use (the idle clock restarts)."""
    layout = Layout(root)
    seen = observe(root)
    if seen.live:
        layout.touch()
    return seen


def observe(root: Path) -> Status:
    """The session of worktree ``root`` as :func:`status` reports it, but looking does not count as use: the idle clock is left alone."""
    return _observe(Layout(root))


def up(root: Path, env: Mapping[str, str], *, max_idle: float = IDLE_S) -> Status:
    """Make the session of ``root`` run and return once every service is ready; a live session is returned as it is, nothing started.

    ``env`` is the environment the supervisor starts in (the defaults and each service's ``env_pass`` names pass on).
    Raises :class:`any_dev.spec.SpecError` for a refused spec and :class:`SessionError` when the supervisor cannot be started
    or does not settle. A session that failed to start comes back with ``record.state == "failed"``, everything stopped.
    """
    layout = Layout(root)
    spec = load_spec(layout.root / SPEC_PATH)
    seen = _observe(layout)
    if seen.live and seen.record is not None and seen.record.state == UP:
        layout.touch()
        return _indexed(seen, env)
    deadline = time.monotonic() + BEFORE_TIMEOUT + sum(s.start_timeout for s in spec.services) + 15.0
    names = tuple(name for s in spec.services for name in s.env_pass)
    spawned: Detached | None = None
    while True:
        held = probe(layout.lock).held
        seen = _observe(layout)
        if seen.record is not None and seen.record.state != STARTING and (seen.live or _is_spawned(seen.record, spawned)):
            return _indexed(seen, env)
        if spawned is None and not held:
            layout.supervisor_log.unlink(missing_ok=True)
            argv = [sys.executable, "-m", "any_dev", "supervise", "--root", str(layout.root), "--max-idle", str(max_idle)]
            spawned = spawn_detached(argv, cwd=layout.root, env=build_env(env, allow=names), log=layout.supervisor_log)
        elif spawned is not None and not held and not alive(spawned.pid, spawned.start):
            tail = "\n".join(tail_lines(layout.supervisor_log, LOG_LINES))
            msg = f"the supervisor exited before it settled the session; {layout.supervisor_log}:\n{tail}"
            raise SessionError(msg)
        if time.monotonic() >= deadline:
            msg = "the session did not settle in time"
            raise SessionError(msg)
        time.sleep(_WAIT)


def stop(root: Path) -> bool:
    """Stop the session of ``root``, services last-started first, sockets released; False when nothing was running.

    The supervisor is asked with SIGTERM, named by pid and start token. Services a dead supervisor left are stopped by the same
    identity; a recorded pid that is now another process is not signalled.
    """
    layout = Layout(root)
    lock = probe(layout.lock)
    if lock.held:
        _stop_supervisor(layout, lock.holder)
    if survivors := reap_orphans(read_record(layout)):
        msg = f"services still running after the stop: pids {', '.join(map(str, survivors))}"
        raise SessionError(msg)
    return lock.held


def restart(root: Path, service: str) -> None:
    """Stop and start ``service`` of the live session; its socket stays held, so its url does not change."""
    layout = Layout(root)
    seen = _observe(layout)
    if not seen.live or seen.record is None:
        msg = "no session is running here"
        raise SessionError(msg)
    if service not in {row.name for row in seen.record.services}:
        msg = f"no service {service!r} (have: {', '.join(row.name for row in seen.record.services)})"
        raise SessionError(msg)
    layout.touch()
    answer = requests.submit(layout, "restart", service, timeout=_RESTART_WAIT, supervised=lambda: probe(layout.lock).held)
    if answer["ok"] is not True:
        msg = f"restart {service} failed: {answer['reason']}"
        raise SessionError(msg)


def _indexed(seen: Status, env: Mapping[str, str]) -> Status:
    """Put a live session in the user's index (again: a pointer deleted or never written comes back); a refusal is carried, not raised."""
    if not seen.live or seen.record is None:
        return seen
    return replace(seen, index_problem=index.register(env, seen.record))


def _stop_supervisor(layout: Layout, holder: Holder | None) -> None:
    if holder is None or holder.start is None or not alive(holder.pid, holder.start):
        msg = f"{layout.lock} is held by a process that cannot be identified; nothing was signalled"
        raise SessionError(msg)
    pid, start = holder.pid, holder.start
    os.kill(pid, signal.SIGTERM)
    end = time.monotonic() + _STOP_WAIT
    while probe(layout.lock).held:
        if time.monotonic() >= end:
            stop_pid(pid, start)  # it did not wind down in time: the same process, by identity, with SIGKILL as the last step
            return
        time.sleep(_WAIT)


def _is_spawned(record: Record, spawned: Detached | None) -> bool:
    return spawned is not None and (record.supervisor_pid, record.supervisor_start) == (spawned.pid, spawned.start)


def _observe(layout: Layout) -> Status:
    lock = probe(layout.lock)
    record = read_record(layout)
    holder = lock.holder
    live = (
        lock.held
        and record is not None
        and holder is not None
        and (record.supervisor_pid, record.supervisor_start) == (holder.pid, holder.start)
    )
    if not live or record is None:
        return Status(layout, live, record, record.services if record is not None else ())
    return Status(layout, live, record, tuple(_probed(row) for row in record.services))


def _probed(row: Row) -> Row:
    if row.url is None or row.ready is None or row.state not in {"up", "unresponsive", "down"}:
        return row
    health = probe_ready(port_of(row.url), row.ready)
    if health.status == "up":
        return replace(row, state="up", reason=None)
    return replace(row, state="down", reason=health.reason)
