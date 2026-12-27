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

from any_proc import run as proc_run

Fake = Callable[[Path, Mapping[str, str]], tuple[int, str] | tuple[int, str, float]]

FOR_EVER = float("inf")

DEFAULTS: dict[tuple[str, ...], Fake] = {}


def exits(code: int, out: str = "") -> Fake:
    return lambda _cwd, _env: (code, out)


def appends(path: Path, text: str = "1", code: int = 0, out: str = "") -> Fake:

    def run(_cwd: Path, _env: Mapping[str, str]) -> tuple[int, str]:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(text)
        return code, out

    return run


def takes(seconds: float, code: int = 0, out: str = "", then: Fake | None = None) -> Fake:

    def run(cwd: Path, env: Mapping[str, str]) -> tuple[int, str, float]:
        done = then(cwd, env) if then else (code, out)
        return done[0], done[1], seconds

    return run


def hangs(out: str = "") -> Fake:
    return takes(FOR_EVER, out=out)


class Procs:
    def __init__(self) -> None:
        self.guarded = True
        self.fakes: dict[tuple[str, ...], Fake] = dict(DEFAULTS)
        self.prefixes: dict[tuple[str, ...], Fake] = {}
        self.calls: list[tuple[str, ...]] = []
        self.problems: list[str] = []
        self.spawns = 0
        self._argv: tuple[str, ...] = ()

    def fake(self, text: str, fn: Fake) -> str:
        self.fakes[tuple(shlex.split(text))] = fn
        return text

    def fake_args(self, text: str, fn: Fake) -> str:
        self.prefixes[tuple(shlex.split(text))] = fn
        return text

    @property
    def argv(self) -> tuple[str, ...]:
        return self._argv

    def ran(self, text: str) -> int:
        return self.calls.count(tuple(shlex.split(text)))

    def check(self) -> None:
        if self.problems:
            raise AssertionError("; ".join(self.problems))

    def check_spawned(self) -> None:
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

    def proc_call(self, real: Callable[..., object]) -> Callable[..., object]:

        def call(
            argv: Sequence[str],
            *,
            args: Mapping[str, object] | None = None,
            cwd: object = None,
            env: object = None,
            timeout: object = None,
            **kw: object,
        ) -> object:
            hit = self._find(argv)
            if hit is None:
                return real(argv, args=args, cwd=cwd, env=env, timeout=timeout, **kw)
            max_bytes = kw.get("max_args_bytes")
            proc_run.encode_args(args, max_bytes=max_bytes if isinstance(max_bytes, int) else proc_run.DEFAULT_MAX_ARGS_BYTES)
            code, out, wall = self._answer(hit, cwd, env, timeout)
            if wall:
                return proc_run.Outcome(
                    None, None, "", int(float(timeout) * 1000) if isinstance(timeout, (int, float)) else 0, timed_out=True
                )
            return proc_run.Outcome(proc_run.parse_result(out), code, "", 0)

        return call

    def guard(self, real_init: Callable[..., None]) -> Callable[..., None]:

        def init(popen: subprocess.Popen[bytes], args: object, *a: object, **kw: object) -> None:
            if self.guarded:
                shown = " ".join(map(str, args))[:200] if isinstance(args, (list, tuple)) else str(args)[:200]
                self.problems.append(f"spawned a real process: {shown}")
                raise AssertionError(self.problems[-1] + ": a logic test answers its commands with fakes")
            self.spawns += 1
            real_init(popen, args, *a, **kw)

        return init

    def fork(self, real: Callable[[], int]) -> Callable[[], int]:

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
    with _patched(Procs()) as procs:
        yield procs


@contextlib.contextmanager
def install_real() -> Generator[Procs]:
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
        stack.enter_context(mock.patch.object(proc_run, "call", procs.proc_call(proc_run.call)))
        stack.enter_context(mock.patch.object(subprocess.Popen, "__init__", procs.guard(subprocess.Popen.__init__)))
        stack.enter_context(mock.patch.object(os, "fork", procs.fork(os.fork)))
        yield procs


__all__ = ["DEFAULTS", "FOR_EVER", "Fake", "Procs", "appends", "exits", "hangs", "install", "install_real", "takes"]
