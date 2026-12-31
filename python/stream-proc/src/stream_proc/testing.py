from __future__ import annotations

import shutil
import subprocess
from contextvars import ContextVar
from inspect import signature
from subprocess import Popen
from typing import TYPE_CHECKING, override

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence


_CALLING: ContextVar[bool] = ContextVar("stream_proc_test_run", default=False)


_NOOP = shutil.which("true") or "true"


def popen_from_run(
    run: Callable[..., subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]],
) -> Callable[..., subprocess.Popen[bytes]]:
    class Command(Popen[bytes]):
        def __init__(self, args: Sequence[str], **options: object) -> None:
            self.command = args
            self.options = {
                key: value
                for key, value in options.items()
                if key != "start_new_session"
                and value is not None
                and not (key == "shell" and value is False)
                and not (key == "close_fds" and value is True)
            }
            super().__init__([_NOOP], stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)

        @override
        def communicate(self, input: bytes | None = None, timeout: float | None = None) -> tuple[bytes, bytes]:
            super().communicate(timeout=timeout)
            options = dict(self.options)
            if options.get("stdout") == subprocess.PIPE and options.get("stderr") == subprocess.PIPE:
                options.pop("stdout")
                options.pop("stderr")
                options["capture_output"] = True
            options.update(check=False, timeout=timeout)
            if input is not None:
                options["input"] = input
            token = _CALLING.set(True)
            try:
                done = run(self.command, **options)
            finally:
                _CALLING.reset(token)
            self.returncode = done.returncode
            return _bytes(done.stdout), _bytes(done.stderr)

    def spawn(args: Sequence[str], **options: object) -> Popen[bytes]:
        if _CALLING.get() or not options.get("start_new_session"):
            bound = signature(Popen).bind(args, **options)
            return Popen(*bound.args, **bound.kwargs)
        return Command(args, **options)

    return spawn


def _bytes(value: str | bytes | None) -> bytes:
    return value.encode() if isinstance(value, str) else value or b""
