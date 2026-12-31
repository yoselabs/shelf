from __future__ import annotations

import locale
import signal
import subprocess
import threading
from contextlib import contextmanager
from typing import IO, TYPE_CHECKING, Literal, TypedDict, Unpack

from stream_proc.errors import StreamProcError
from stream_proc.hold import TermHold
from stream_proc.tree import stop_tree_report

if TYPE_CHECKING:
    import os
    from collections.abc import Generator, Mapping, Sequence
    from types import FrameType


def _terminate(signum: int, _frame: FrameType | None) -> None:
    raise SystemExit(128 + signum)


@contextmanager
def _default_term() -> Generator[None]:
    if threading.current_thread() is not threading.main_thread() or signal.getsignal(signal.SIGTERM) != signal.SIG_DFL:
        yield
        return
    previous = signal.signal(signal.SIGTERM, _terminate)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


class _Options(TypedDict, total=False):
    input: str | bytes | None
    timeout: float | None
    check: bool
    capture_output: bool
    cwd: str | os.PathLike[str] | None
    env: Mapping[str, str] | None
    stdin: int | IO[bytes] | IO[str] | None
    stdout: int | IO[bytes] | IO[str] | None
    stderr: int | IO[bytes] | IO[str] | None
    shell: bool
    start_new_session: bool
    close_fds: bool


class _TextOptions(_Options, total=False):
    encoding: str | None
    errors: str | None


def completed(
    args: Sequence[str] | str,
    **options: Unpack[_Options],
) -> subprocess.CompletedProcess[bytes]:
    with _default_term():
        return _completed(args, **options)


def completed_text(args: Sequence[str] | str, **options: Unpack[_TextOptions]) -> subprocess.CompletedProcess[str]:
    encoding = options.pop("encoding", None) or locale.getpreferredencoding(do_setlocale=False)
    errors = options.pop("errors", None) or "strict"
    check = options.pop("check", False)
    data = options.get("input")
    if isinstance(data, str):
        options["input"] = data.encode(encoding, errors)
    binary_options: _Options = options
    done = completed(args, **binary_options)
    decoded = subprocess.CompletedProcess(
        done.args,
        done.returncode,
        _decoded(done.stdout, encoding, errors),
        _decoded(done.stderr, encoding, errors),
    )
    if check:
        decoded.check_returncode()
    return decoded


def _decoded(data: bytes | None, encoding: str, errors: str) -> str | None:
    return None if data is None else data.decode(encoding, errors).replace("\r\n", "\n").replace("\r", "\n")


class _CommandTree:
    def __init__(self, child: subprocess.Popen[bytes] | subprocess.Popen[str]) -> None:
        self.child = child

    def __enter__(self) -> None:
        return

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, _trace: object) -> Literal[False]:
        if error is not None:
            with TermHold() as cancellation:
                report = stop_tree_report(self.child)
                cancellation.replay()
            if report.error or report.survivors:
                message = f"process tree cleanup failed: {report}"
                group = "command and cleanup failed"
                raise BaseExceptionGroup(group, [error, StreamProcError(message)]) from None
        return False


def _completed(
    args: Sequence[str] | str,
    **options: Unpack[_Options],
) -> subprocess.CompletedProcess[bytes]:
    input_data = options.pop("input", None)
    capture_output = options.pop("capture_output", False)
    check = options.pop("check", False)
    timeout = options.pop("timeout", None)
    if input_data is not None:
        if options.get("stdin") is not None:
            message = "stdin and input arguments may not both be used"
            raise ValueError(message)
        options["stdin"] = subprocess.PIPE
    if capture_output:
        if options.get("stdout") is not None or options.get("stderr") is not None:
            message = "stdout and stderr arguments may not be used with capture_output"
            raise ValueError(message)
        options.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if isinstance(input_data, str):
        message = "binary input must be bytes"
        raise TypeError(message)
    with TermHold() as hold:
        child = subprocess.Popen(
            args,
            stdin=options.get("stdin"),
            stdout=options.get("stdout"),
            stderr=options.get("stderr"),
            cwd=options.get("cwd"),
            env=options.get("env"),
            shell=options.get("shell", False),
            start_new_session=True,
            close_fds=options.get("close_fds", True),
        )
    try:
        with _CommandTree(child):
            hold.replay()
            out, err = child.communicate(input_data, timeout=timeout)
    finally:
        for pipe in (child.stdin, child.stdout, child.stderr):
            if pipe is not None:
                pipe.close()
    done = subprocess.CompletedProcess(args, child.wait(), out, err)
    if check:
        done.check_returncode()
    return done
