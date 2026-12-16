"""Answer child processes in memory so a logic test never spawns.

A fake is ``(cwd, env) -> (exit, output)`` or ``(exit, output, seconds)``, registered under a short command text.
:func:`install` puts the fakes where a program's spawns go (``stream_proc.run``, ``stream_proc.capture``, ``subprocess.run``) and guards
the rest: a real process (any ``Popen``) or a ``fork`` fails the test naming its argv. A fake that
reports seconds past the command's own limit is reported stopped there, and nothing sleeps.

Callers must reach the spawns through the module (``stream_proc.run(...)``, ``subprocess.run(...)``), as a ``from`` import taken
before :func:`install` keeps the real function. A test whose subject is the process itself runs :func:`install_real`: an
unregistered command runs for real and ``Procs.check_spawned()`` fails a test that never spawned. A fake sees only the ``env`` its
caller passed (an empty one when none), never this process's environment.
"""

from __future__ import annotations

import contextlib
import os
import shlex
import subprocess
from collections.abc import Callable, Generator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

import stream_proc

Fake = Callable[[Path, Mapping[str, str]], tuple[int, str] | tuple[int, str, float]]

#: A command that runs for ever: the seconds it reports are past every limit.
FOR_EVER = float("inf")

#: Answered without being registered; a test's own registration wins.
DEFAULTS: dict[tuple[str, ...], Fake] = {}


def exits(code: int, out: str = "") -> Fake:
    """A command that exits ``code`` with ``out``."""
    return lambda _cwd, _env: (code, out)


def appends(path: Path, text: str = "1", code: int = 0, out: str = "") -> Fake:
    """A command that adds ``text`` to ``path`` on each run (so the file counts the runs) and exits ``code``."""

    def run(_cwd: Path, _env: Mapping[str, str]) -> tuple[int, str]:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(text)
        return code, out

    return run


def takes(seconds: float, code: int = 0, out: str = "", then: Fake | None = None) -> Fake:
    """A command that runs ``seconds`` (reported, never slept); ``then`` runs first and its exit and output win."""

    def run(cwd: Path, env: Mapping[str, str]) -> tuple[int, str, float]:
        done = then(cwd, env) if then else (code, out)
        return done[0], done[1], seconds

    return run


def hangs(out: str = "") -> Fake:
    """A command that runs past any limit."""
    return takes(FOR_EVER, out=out)


class Procs:
    """The fakes of one test, what ran, and what went wrong."""

    def __init__(self) -> None:
        self.guarded = True  # a real spawn or fork fails the test; install_real turns it off
        self.fakes: dict[tuple[str, ...], Fake] = dict(DEFAULTS)
        self.prefixes: dict[tuple[str, ...], Fake] = {}
        self.calls: list[tuple[str, ...]] = []
        self.problems: list[str] = []
        self.spawns = 0
        self._argv: tuple[str, ...] = ()

    def fake(self, text: str, fn: Fake) -> str:
        """Answer exactly the command ``text`` (split like a shell). Returns ``text``."""
        self.fakes[tuple(shlex.split(text))] = fn
        return text

    def fake_args(self, text: str, fn: Fake) -> str:
        """Answer the command ``text`` followed by any arguments (read them with :attr:`argv`). Returns ``text``."""
        self.prefixes[tuple(shlex.split(text))] = fn
        return text

    @property
    def argv(self) -> tuple[str, ...]:
        """The command of the fake that is running, after an ``env K=V`` prefix."""
        return self._argv

    def ran(self, text: str) -> int:
        """How many times the command ``text`` ran."""
        return self.calls.count(tuple(shlex.split(text)))

    def check(self) -> None:
        """Fail with every problem seen."""
        if self.problems:
            raise AssertionError("; ".join(self.problems))

    def check_spawned(self) -> None:
        """:meth:`check`, and fail when a real-process test never started a process or a fork: it is a logic test, give it fakes."""
        self.check()
        if not self.spawns:
            message = "a real-process test never started a process or a fork: it is a logic test, give it fakes"
            raise AssertionError(message)

    def _find(self, argv: Sequence[str]) -> _Hit | None:
        words = tuple(argv)
        extra: dict[str, str] = {}
        if words and words[0] == "env":
            i = 1
            while i < len(words) and "=" in words[i] and not words[i].startswith("-"):
                name, _, value = words[i].partition("=")
                extra[name] = value
                i += 1
            words = words[i:]
        if not words:
            return None
        found = self.fakes.get(words) or next((f for k, f in self.prefixes.items() if words[: len(k)] == k), None)
        self._argv = words
        return _Hit(words, found, extra) if found else None

    def _answer(self, hit: _Hit, cwd: object, env: object, timeout: object) -> tuple[int, str, bool]:
        self.calls.append(hit.words)
        base: Mapping[str, str] = env if isinstance(env, dict) else {}
        code, out, *rest = hit.fake(Path(str(cwd)) if cwd else Path.cwd(), {**base, **hit.extra})
        return code, out, bool(rest) and isinstance(timeout, (int, float)) and rest[0] > timeout

    def subprocess_run(self, real: Callable[..., object]) -> Callable[..., object]:
        """A ``subprocess.run`` that answers registered commands and passes the rest to ``real``."""

        def run(argv: Sequence[str], *a: object, **kw: object) -> object:
            hit = self._find(argv)
            if hit is None:
                return real(argv, *a, **kw)
            code, out, wall = self._answer(hit, kw.get("cwd"), kw.get("env"), kw.get("timeout"))
            if wall:
                timeout = kw.get("timeout")
                raise subprocess.TimeoutExpired(argv, float(timeout) if isinstance(timeout, (int, float)) else 0.0, out.encode())
            text = bool(kw.get("text") or kw.get("encoding") or kw.get("universal_newlines"))
            captured = kw.get("capture_output") or kw.get("stdout") == subprocess.PIPE
            done = subprocess.CompletedProcess(argv, code, (out if text else out.encode()) if captured else None, None)
            if kw.get("check") and done.returncode:
                raise subprocess.CalledProcessError(done.returncode, argv, done.stdout, None)
            return done

        return run

    def stream_run(self, real: Callable[..., object]) -> Callable[..., object]:
        """A ``stream_proc.run`` that answers registered commands and passes the rest to ``real``."""

        def run(
            argv: Sequence[str],
            *,
            cwd: object = None,
            env: object = None,
            on_stdout: Callable[[str], None] | None = None,
            timeout: object = None,
            **kw: object,
        ) -> object:
            hit = self._find(argv)
            if hit is None:
                return real(argv, cwd=cwd, env=env, on_stdout=on_stdout, timeout=timeout, **kw)
            code, out, wall = self._answer(hit, cwd, env, timeout)
            if out and on_stdout:
                on_stdout(out if out.endswith("\n") else out + "\n")
            if wall:
                return stream_proc.Result(None, None, "wall", 0, 0, None, float(timeout) if isinstance(timeout, (int, float)) else 0.0)
            return stream_proc.Result(None if code < 0 else code, -code if code < 0 else None, None, 0, 0, None, 0.0)

        return run

    def stream_capture(self, real: Callable[..., object]) -> Callable[..., object]:
        """A ``stream_proc.capture`` that answers registered commands and passes the rest to ``real``."""

        def capture(argv: Sequence[str], *, cwd: object = None, env: object = None, timeout: object = None, **kw: object) -> object:
            hit = self._find(argv)
            if hit is None:
                return real(argv, cwd=cwd, env=env, timeout=timeout, **kw)
            code, out, wall = self._answer(hit, cwd, env, timeout)
            if wall:
                return stream_proc.Captured(
                    124, out.encode(), b"", float(timeout) if isinstance(timeout, (int, float)) else 0.0, timed_out=True
                )
            return stream_proc.Captured(code, out.encode(), b"", 0.0, timed_out=False)

        return capture

    def guard(self, real_init: Callable[..., None]) -> Callable[..., None]:
        """A ``Popen.__init__`` that fails a guarded test naming the argv, and counts a real spawn otherwise."""

        def init(popen: subprocess.Popen[bytes], args: object, *a: object, **kw: object) -> None:
            if self.guarded:
                shown = " ".join(map(str, args))[:200] if isinstance(args, (list, tuple)) else str(args)[:200]
                self.problems.append(f"spawned a real process: {shown}")
                raise AssertionError(self.problems[-1] + ": a logic test answers its commands with fakes")
            self.spawns += 1
            real_init(popen, args, *a, **kw)

        return init

    def fork(self, real: Callable[[], int]) -> Callable[[], int]:
        """An ``os.fork`` that fails a guarded test and counts a real fork otherwise."""

        def fork() -> int:
            if self.guarded:
                self.problems.append("forked a real process")
                raise AssertionError(self.problems[-1] + ": a logic test forks nothing")
            self.spawns += 1
            return real()

        return fork


@dataclass(frozen=True, slots=True)
class _Hit:
    words: tuple[str, ...]
    fake: Fake
    extra: dict[str, str]


@contextlib.contextmanager
def install() -> Generator[Procs]:
    """Put the fakes in place of the spawns for the ``with`` block and yield the :class:`Procs` to register them on.

    A real spawn or fork fails the test naming its argv.
    """
    with _patched(Procs()) as procs:
        yield procs


@contextlib.contextmanager
def install_real() -> Generator[Procs]:
    """:func:`install` for a test whose subject is the process itself: an unregistered command runs for real and spawns are counted."""
    procs = Procs()
    procs.guarded = False
    with _patched(procs):
        yield procs


@contextlib.contextmanager
def _patched(procs: Procs) -> Generator[Procs]:
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(subprocess, "run", procs.subprocess_run(subprocess.run)))
        stack.enter_context(mock.patch.object(stream_proc, "run", procs.stream_run(stream_proc.run)))
        stack.enter_context(mock.patch.object(stream_proc, "capture", procs.stream_capture(stream_proc.capture)))
        stack.enter_context(mock.patch.object(subprocess.Popen, "__init__", procs.guard(subprocess.Popen.__init__)))
        stack.enter_context(mock.patch.object(os, "fork", procs.fork(os.fork)))
        yield procs


__all__ = ["DEFAULTS", "FOR_EVER", "Fake", "Procs", "appends", "exits", "hangs", "install", "install_real", "takes"]
