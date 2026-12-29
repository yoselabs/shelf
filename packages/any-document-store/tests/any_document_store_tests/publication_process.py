from __future__ import annotations

import fcntl
import os
import sys
import tempfile
import traceback
from collections.abc import Callable, Generator
from contextlib import contextmanager
from multiprocessing import get_context
from pathlib import Path
from typing import IO, TYPE_CHECKING, Literal, Self

import pytest

if TYPE_CHECKING:
    from multiprocessing.connection import Connection
    from types import TracebackType

type Trace = list[tuple[str, str]]
type Boundary = Callable[[str, int | str | Path, int | None], None]


class InterruptedStream:
    def __init__(self, stream: IO[bytes], boundary: Boundary) -> None:
        self.stream, self.boundary = stream, boundary

    def __enter__(self) -> Self:
        self.stream.__enter__()
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None) -> bool | None:
        return self.stream.__exit__(kind, error, trace)

    def fileno(self) -> int:
        return self.stream.fileno()

    def flush(self) -> None:
        self.stream.flush()

    def write(self, data: bytes) -> int:
        split = max(1, len(data) // 2)
        written = self.stream.write(data[:split])
        self.stream.flush()
        self.boundary("write", self.stream.fileno(), None)
        return written + self.stream.write(data[split:])


def descriptor_path(fd: int) -> Path:
    if hasattr(fcntl, "F_GETPATH"):
        return Path(os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, b"\0" * 1024).split(b"\0", 1)[0]))
    return Path(f"/proc/self/fd/{fd}").readlink()


def boundary_operation(original: Callable[..., object], kind: str, target_index: int, boundary: Boundary) -> Callable[..., object]:
    def operation(*args: object, **kwargs: object) -> object:
        result = original(*args, **kwargs)
        target, descriptor = args[target_index], kwargs.get("dir_fd")
        if not isinstance(target, (int, str, Path)):
            message = f"unexpected publication target: {target!r}"
            raise TypeError(message)
        if descriptor is not None and not isinstance(descriptor, int):
            message = f"unexpected directory descriptor: {descriptor!r}"
            raise TypeError(message)
        boundary(kind, target, descriptor)
        return result

    return operation


def publication_boundaries(root: Path, stop: int, connection: Connection, *, journal: Path) -> Trace:
    base = root.resolve().parent
    boundaries: Trace = []

    def boundary(kind: str, target: int | str | Path, dir_fd: int | None = None) -> None:
        path = descriptor_path(target) if isinstance(target, int) else Path(target)
        if dir_fd is not None and not path.is_absolute():
            path = descriptor_path(dir_fd) / path
        if not (
            path.is_relative_to(base) or path == journal or (path.parent == journal.parent and path.name.startswith(f".{journal.name}."))
        ):
            return
        boundaries.append((kind, str(path)))
        if len(boundaries) == stop:
            connection.send(boundaries)
            os._exit(73)

    mkstemp, fdopen = tempfile.mkstemp, os.fdopen

    def temporary(*, prefix: str, suffix: str, **options: str | Path) -> tuple[int, str]:
        descriptor, path = mkstemp(prefix=prefix, suffix=suffix, dir=options["dir"])
        boundary("temporary", path)
        return descriptor, path

    def opening(fd: int, mode: Literal["wb"]) -> InterruptedStream:
        return InterruptedStream(fdopen(fd, mode), boundary)

    patch = pytest.MonkeyPatch()
    patch.setattr(tempfile, "mkstemp", temporary)
    patch.setattr(os, "fdopen", opening)
    for name in ("replace", "link", "unlink", "chmod", "fchmod", "fsync", "rmdir", "mkdir"):
        patch.setattr(os, name, boundary_operation(getattr(os, name), name, 1 if name in {"replace", "link"} else 0, boundary))
    return boundaries


def run_child(directory: Path, stop: int, connection: Connection, operation: Callable[..., None]) -> None:
    try:
        operation(directory, {}, {}, stop, connection, recovering=False)
    finally:
        if error := sys.exception():
            traceback.print_exception(error)
            connection.send(("failure", str(error)))
            os._exit(1)


def zygote(connection: Connection, operation: Callable[..., None]) -> None:
    try:
        while True:
            request = connection.recv()
            if request is None:
                return
            directory, stop = request
            context = get_context("fork")
            parent, child = context.Pipe(duplex=False)
            process = context.Process(target=run_child, args=(directory, stop, child, operation))
            try:
                process.start()
                child.close()
                trace: Trace = []
                if parent.poll(30):
                    try:
                        trace = parent.recv()
                    except EOFError:
                        trace = []
                process.join(30)
                if process.is_alive():
                    process.kill()
                    process.join()
                connection.send((process.exitcode, trace))
            finally:
                parent.close()
                child.close()
                process.close()
    finally:
        connection.close()


class PublicationZygote:
    def __init__(self, operation: Callable[..., None]) -> None:
        context = get_context("spawn")
        self.connection, self.child = context.Pipe()
        self.process = context.Process(target=zygote, args=(self.child, operation))

    @contextmanager
    def running(self) -> Generator[PublicationZygote]:
        try:
            self.process.start()
            self.child.close()
            yield self
        finally:
            self.connection.send(None)
            self.process.join(35)
            if self.process.is_alive():
                self.process.kill()
                self.process.join()
            self.connection.close()
            self.child.close()
            self.process.close()

    def run_interruption(self, root: Path, _events: object, _content: object, stop: int = 0) -> tuple[int, Trace]:
        self.connection.send((root, stop))
        assert self.connection.poll(65), "publication helper did not report"
        status, trace = self.connection.recv()
        assert status in {0, 73}, f"publication child failed (exitcode {status})"
        return status, trace
