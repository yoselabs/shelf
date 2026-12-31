from __future__ import annotations

import signal
import subprocess
import threading
from contextlib import contextmanager
from typing import IO, TYPE_CHECKING, Literal, TypedDict, Unpack, cast, overload

from stream_proc.errors import StreamProcError
from stream_proc.hold import TermHold, popen_held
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
    encoding: str | None
    errors: str | None
    start_new_session: bool
    close_fds: bool


@overload
def completed(
    args: Sequence[str] | str,
    *,
    text: Literal[True],
    **options: Unpack[_Options],
) -> subprocess.CompletedProcess[str]: ...


@overload
def completed(
    args: Sequence[str] | str,
    *,
    text: Literal[False] = False,
    **options: Unpack[_Options],
) -> subprocess.CompletedProcess[bytes]: ...


@overload
def completed(
    args: Sequence[str] | str,
    *,
    text: bool,
    **options: Unpack[_Options],
) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]: ...


def completed(
    args: Sequence[str] | str,
    *,
    text: bool = False,
    **options: Unpack[_Options],
) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
    with _default_term():
        return _completed(args, text=text, **options)


def _completed(
    args: Sequence[str] | str,
    *,
    text: bool,
    **options: Unpack[_Options],
) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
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
    options["start_new_session"] = True
    child, hold = popen_held(args, text=text, **options)
    try:
        hold.replay()
        out, err = child.communicate(cast("bytes | None", input_data), timeout=timeout)
    except BaseException as error:
        with TermHold() as cancellation:
            report = stop_tree_report(child)
            cancellation.replay()
        if report.error or report.survivors:
            message = f"process tree cleanup failed: {report}"
            group = "command and cleanup failed"
            raise BaseExceptionGroup(group, [error, StreamProcError(message)]) from None
        raise
    finally:
        for pipe in (child.stdin, child.stdout, child.stderr):
            if pipe is not None:
                pipe.close()
    done = subprocess.CompletedProcess(args, child.wait(), out, err)
    if check:
        done.check_returncode()
    return cast("subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]", done)
