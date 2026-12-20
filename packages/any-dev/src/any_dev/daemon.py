"""The supervisor process of one worktree's session: holds the sockets, keeps the services, answers requests, ends the session.

Started detached by ``up``; the lock ``session.lock`` is held for its whole life, so the kernel says whether it lives.
"""

from __future__ import annotations

import os
import signal
import sys
import time
import uuid
from dataclasses import replace
from typing import TYPE_CHECKING

from any_proc.supervise import State
from child_env import build_env
from process_lock import LockHeldError, ProcessLock
from stream_proc import capture, descendants, proc_start, table

from any_dev import requests
from any_dev.errors import DevError
from any_dev.hold import NoPortError
from any_dev.launch import Running
from any_dev.layout import Layout
from any_dev.orphans import reap_orphans
from any_dev.record import FAILED, STARTING, STOPPED, UP, Record, Row, read_record, write_record
from any_dev.spec import BEFORE_TIMEOUT, SPEC_PATH, Spec, SpecError, load_spec
from any_dev.watcher import Watcher

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path
    from types import FrameType

HEALTH_EVERY = 1.0
EDITS_EVERY = 0.4  # the poll of `restart_on` files; a save is acted on after the second poll that sees it, 0.4 to 0.8 s later
TICK = 0.1
_MB = 1024 * 1024


class StopRequestedError(DevError):
    """A stop was asked for (SIGTERM, SIGINT) while something was waiting."""


class Session:
    """One run of a worktree's session, from the first socket to the final record."""

    def __init__(self, layout: Layout, spec: Spec, environ: Mapping[str, str], *, max_idle: float) -> None:
        self._layout = layout
        self._spec = spec
        self._max_idle = max_idle
        self._id = uuid.uuid4().hex[:8]
        self._stopping = False
        self._raise_on_stop = False
        self._urls: dict[str, str] = {}
        self._watcher = Watcher()
        pid = os.getpid()
        self._identity = (pid, proc_start(pid) or "")
        self._started = time.time()
        self._environ = build_env(environ, allow=tuple(name for s in spec.services for name in s.env_pass))
        self._running = [
            Running(s, layout, session=self._id, environ=self._environ, urls=self._urls, watcher=self._watcher, sleep=self._sleep)
            for s in spec.services
        ]
        self._written: Record | None = None

    def run(self) -> int:
        """Serve until stopped; the exit code is 0 for a session that ended as asked, 1 for one that failed to start."""
        for signum in (signal.SIGTERM, signal.SIGINT):
            signal.signal(signum, self._on_signal)
        outcome: tuple[str, str | None, str | None] = (STOPPED, None, None)
        try:
            self._publish(STARTING, None, None)
            outcome = self._start() or self._serve()
        except StopRequestedError:
            outcome = (STOPPED, None, None)
        finally:
            self._finish(*outcome)
        return 1 if outcome[0] == FAILED else 0

    def _on_signal(self, _signum: int, _frame: FrameType | None) -> None:
        self._stopping = True
        if self._raise_on_stop:
            raise StopRequestedError

    def _sleep(self, seconds: float) -> None:
        if self._stopping:
            raise StopRequestedError
        time.sleep(seconds)

    def _start(self) -> tuple[str, str | None, str | None] | None:
        """Claim the sockets, run ``before``, start every service in order; None when all are ready, else the failure."""
        try:
            for running in self._running:
                running.claim()
        except (NoPortError, OSError) as exc:
            return FAILED, f"cannot hold a port: {exc}", None
        self._publish(STARTING, None, None)
        if self._spec.before and (failure := self._before()) is not None:
            return failure
        for running in self._running:
            name = running.service.name
            if running.supervisor.start() is not State.up:
                self._publish(STARTING, None, None)
                return FAILED, f"{name}: {running.supervisor.reason}", name
            self._urls[name] = running.url or ""
            self._publish(STARTING, None, None)
        self._publish(UP, None, None)
        return None

    def _before(self) -> tuple[str, str | None, str | None] | None:
        log = self._layout.log("before")
        log.parent.mkdir(parents=True, exist_ok=True)
        self._raise_on_stop = True
        try:
            result = capture(self._spec.before, cwd=self._layout.root, env=self._environ, timeout=BEFORE_TIMEOUT)
        finally:
            self._raise_on_stop = False
        log.write_bytes(result.out + result.err)
        if result.exit == 0:
            return None
        why = "timed out" if result.timed_out else f"exited {result.exit}"
        return FAILED, f"before: {' '.join(self._spec.before)} {why}", "before"

    def _serve(self) -> tuple[str, str | None, str | None]:
        """The running session's loop: answer requests every tick, check the services, the memory and the idle clock each second."""
        next_check = next_edits = 0.0
        while not self._stopping:
            self._answer_requests()
            if time.monotonic() >= next_edits:
                next_edits = time.monotonic() + EDITS_EVERY
                self._restart_edited()
            if time.monotonic() >= next_check:
                next_check = time.monotonic() + HEALTH_EVERY
                self._watcher.ensure()
                for running in self._running:
                    running.supervisor.supervise()
                if (reason := self._over_memory() or self._idle()) is not None:
                    return STOPPED, reason, None
                self._publish(UP, None, None)
            self._sleep(TICK)
        return STOPPED, None, None

    def _answer_requests(self) -> None:
        for path, body in requests.pending(self._layout):
            by_name = {r.service.name: r for r in self._running}
            target = by_name.get(body.get("service", ""))
            if body.get("action") != "restart" or target is None:
                requests.answer(path, {"ok": False, "reason": f"cannot {body.get('action')} {body.get('service')!r}"})
                continue
            state = target.supervisor.restart()
            self._publish(UP, None, None)
            ok = state is State.up
            requests.answer(path, {"ok": ok, "reason": None if ok else target.supervisor.reason})

    def _restart_edited(self) -> None:
        """Restart, alone, each service whose ``restart_on`` files were saved; its socket stays held, so its url does not change."""
        for running in self._running:
            if running.edited():
                running.supervisor.restart()
                self._publish(UP, None, None)

    def _over_memory(self) -> str | None:
        cap = self._spec.max_rss_mb
        if cap is None:
            return None
        rows = table()
        sizes: dict[str, int] = {}
        for running in self._running:
            pid = running.pid
            if pid is not None and pid in rows:
                sizes[running.service.name] = rows[pid].rss + sum(p.rss for p in descendants(pid, rows))
        total = sum(sizes.values())
        if total <= cap * _MB:
            return None
        biggest = max(sizes, key=lambda name: sizes[name])
        return f"max_rss_mb: the services hold {total // _MB} MB, over the cap of {cap} MB (largest: {biggest}, {sizes[biggest] // _MB} MB)"

    def _idle(self) -> str | None:
        if self._max_idle <= 0:
            return None
        quiet = time.time() - self._layout.touched.stat().st_mtime
        if quiet < self._max_idle:
            return None
        return f"idle: nothing asked about the session for {quiet:.0f} s (max_idle {self._max_idle:g} s)"

    def _rows(self) -> tuple[Row, ...]:
        return tuple(r.row() for r in self._running)

    def _record(self, state: str, reason: str | None, failed: str | None, rows: tuple[Row, ...]) -> Record:
        pid, start = self._identity
        return Record(
            session=self._id,
            repo=self._layout.repo.name,
            worktree=str(self._layout.root),
            supervisor_pid=pid,
            supervisor_start=start,
            started=self._started,
            max_idle=self._max_idle,
            state=state,
            reason=reason,
            failed=failed,
            services=rows,
        )

    def _publish(self, state: str, reason: str | None, failed: str | None) -> None:
        record = self._record(state, reason, failed, self._rows())
        if record != self._written:
            write_record(self._layout, record)
            self._written = record

    def _finish(self, state: str, reason: str | None, failed: str | None) -> None:
        """Stop every service (last started first), release the sockets, and leave the final record before the lock goes."""
        rows = self._rows()
        for running in reversed(self._running):
            running.supervisor.stop()
            running.close()
        self._watcher.close()
        left = tuple(replace(row, state="down", pid=None, start=None) if row.name == failed else self._stopped(row) for row in rows)
        write_record(self._layout, self._record(state, reason, failed, left))

    @staticmethod
    def _stopped(row: Row) -> Row:
        return replace(row, state="stopped", pid=None, start=None, reason=None)


def serve(root: Path, environ: Mapping[str, str], *, max_idle: float) -> int:
    """The ``supervise`` verb: take the session lock of ``root`` and run its session; the exit code is the session's."""
    layout = Layout(root)
    try:
        lock = ProcessLock.acquire(layout.lock, timeout=0.0, label="any-dev supervisor")
    except LockHeldError as exc:
        sys.stderr.write(f"another supervisor owns this session, nothing started: {exc}\n")
        return 0  # the caller waits on that supervisor's record
    with lock:
        reap_orphans(read_record(layout))
        layout.touch()
        try:
            spec = load_spec(layout.root / SPEC_PATH)
        except SpecError as exc:
            write_record(layout, _refused(layout, str(exc)))
            return 1
        return Session(layout, spec, environ, max_idle=max_idle).run()


def _refused(layout: Layout, reason: str) -> Record:
    pid = os.getpid()
    return Record("", layout.repo.name, str(layout.root), pid, proc_start(pid) or "", time.time(), 0.0, FAILED, reason, None, ())
