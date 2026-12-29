from __future__ import annotations

import os
import threading
import time
from typing import IO, TYPE_CHECKING

from async_scope import cleanup_sync

from stream_proc._wait import readable, writable
from stream_proc.errors import StreamProcError

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable, Iterator

MAX_LINE = 1 << 20
_POLL_S = 0.05
_CHUNK = 65536


def check_max_line(max_line: int) -> None:
    if max_line < 1:
        message = f"max_line must be >= 1, got {max_line}"
        raise ValueError(message)


class PumpStuckError(StreamProcError):
    def __init__(self, running: tuple[str, ...], waited: float) -> None:
        super().__init__(f"a pump callback did not return within {waited}s: {', '.join(running) or 'a reader'}")
        self.running = running


class _Guard:
    def __init__(self, name: str, fn: Callable[[bytes], None], fail: Callable[[BaseException], None]) -> None:
        self.name, self.fn, self.fail = name, fn, fail
        self.dead = False
        self.inside = False

    def __call__(self, raw: bytes) -> None:
        if self.dead:
            return
        self.inside = True
        try:
            self.fn(raw)
        except BaseException as exc:  # noqa: BLE001
            self.dead = True
            self.fail(exc)
        finally:
            self.inside = False


class _Lines:
    def __init__(
        self,
        stream: IO[bytes],
        cb: _Guard | None,
        touch: _Guard | None,
        *,
        max_line: int,
        quit_: threading.Event,
        count_cut: Callable[[], None],
        tap: _Guard | None = None,
    ) -> None:
        self.tap = tap
        self.stream, self.cb, self.touch, self.max_line, self.quit, self.count_cut = stream, cb, touch, max_line, quit_, count_cut

    def emit(self, raw: bytes) -> None:
        if self.cb is not None:
            self.cb(raw)

    def cut(self, data: bytes) -> bytes:
        while len(data) >= self.max_line:
            self.emit(data[: self.max_line])
            data = data[self.max_line :]
            self.count_cut()
        return data

    def chunks(self) -> Iterator[bytes]:
        fd = self.stream.fileno()
        while not self.quit.is_set():
            if not readable(fd, _POLL_S):
                continue
            chunk = os.read(fd, min(_CHUNK, self.max_line))
            if not chunk:
                return
            if self.touch is not None:
                self.touch(chunk)
            if self.tap is not None:
                self.tap(chunk)
            yield chunk

    def run(self) -> None:
        pending = b""
        for chunk in self.chunks():
            *lines, rest = (pending + chunk).split(b"\n")
            for line in lines:
                if tail := self.cut(line + b"\n"):
                    self.emit(tail)
            pending = self.cut(rest)
        if pending:
            self.emit(pending)


class Pump:
    def __init__(
        self,
        p: subprocess.Popen[bytes],
        *,
        on_stdout: Callable[[bytes], None] | None = None,
        on_stderr: Callable[[bytes], None] | None = None,
        stdin: bytes | None = None,
        touch: Callable[[], None] | None = None,
        max_line: int = MAX_LINE,
        stuck_after: float = 30.0,
        on_stdout_chunk: Callable[[bytes], None] | None = None,
    ) -> None:
        check_max_line(max_line)
        self._p = p
        self._stuck_after = stuck_after
        self._error: BaseException | None = None
        self._guards: list[_Guard] = []
        self._quit = threading.Event()
        self._lock = threading.Lock()
        self._splits = 0
        self._threads: list[threading.Thread] = []
        self._plan: list[Callable[[], None]] = []
        touch_guard = None if touch is None else self._guard("touch", lambda _chunk, fn=touch: fn())
        for stream, name, cb in ((p.stdout, "on_stdout", on_stdout), (p.stderr, "on_stderr", on_stderr)):
            if stream is not None:
                tap = self._guard("on_stdout_chunk", on_stdout_chunk) if name == "on_stdout" else None
                reader = _Lines(
                    stream, self._guard(name, cb), touch_guard, max_line=max_line, quit_=self._quit, count_cut=self._count_cut, tap=tap
                )
                self._plan.append(self._kept(reader.run))
        if stdin is not None and p.stdin is not None:
            self._plan.append(self._kept(self._feeder(p.stdin, stdin)))

    @property
    def splits(self) -> int:
        with self._lock:
            return self._splits

    def start(self) -> None:
        self._threads = [threading.Thread(target=work, daemon=True) for work in self._plan]
        for thread in self._threads:
            thread.start()

    def drain(self, seconds: float) -> bool:
        end = time.monotonic() + seconds
        for thread in self._threads:
            thread.join(max(0.0, end - time.monotonic()))
        return not any(thread.is_alive() for thread in self._threads)

    def release(self) -> None:
        self._quit.set()
        end = time.monotonic() + self._stuck_after
        for thread in self._threads:
            thread.join(max(0.0, end - time.monotonic()))
        if any(thread.is_alive() for thread in self._threads):
            raise PumpStuckError(tuple(g.name for g in self._guards if g.inside), self._stuck_after) from self._error
        streams = (self._p.stdin, self._p.stdout, self._p.stderr)
        cleanup_sync(*[stream.close for stream in streams if stream is not None], self._raise_kept)

    def _raise_kept(self) -> None:
        with self._lock:
            error, self._error = self._error, None
        if error is not None:
            raise error

    def _guard(self, name: str, fn: Callable[[bytes], None] | None) -> _Guard | None:
        if fn is None:
            return None
        guard = _Guard(name, fn, self._fail)
        self._guards.append(guard)
        return guard

    def _fail(self, exc: BaseException) -> None:
        with self._lock:
            if self._error is None:
                self._error = exc

    def _kept(self, work: Callable[[], None]) -> Callable[[], None]:

        def run() -> None:
            try:
                work()
            except BaseException as exc:  # noqa: BLE001
                self._fail(exc)

        return run

    def _count_cut(self) -> None:
        with self._lock:
            self._splits += 1

    def _feeder(self, stream: IO[bytes], data: bytes) -> Callable[[], None]:
        def feed() -> None:
            fd = stream.fileno()
            os.set_blocking(fd, False)
            view = memoryview(data)
            try:
                while view and not self._quit.is_set():
                    if not writable(fd, _POLL_S):
                        continue
                    try:
                        view = view[os.write(fd, view[:_CHUNK]) :]
                    except BlockingIOError:
                        continue
            except BrokenPipeError:
                pass
            finally:
                stream.close()

        return feed
