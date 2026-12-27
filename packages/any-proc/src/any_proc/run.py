from __future__ import annotations

import contextlib
import json
import os
import resource
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TextIO, cast

import stream_proc

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

RESULT_MARKER = "__ANY_PROC_RESULT__"

DEFAULT_MAX_ARGS_BYTES = 64 * 1024


class ArgsError(ValueError):
    pass


@dataclass(frozen=True)
class Limits:
    memory_bytes: int | None = None
    file_size_bytes: int | None = None
    process_headroom: int | None = None


@dataclass(frozen=True)
class Outcome:
    result: dict[str, object] | None
    returncode: int | None
    stderr: str
    duration_ms: int
    timed_out: bool = False
    survivors: tuple[int, ...] = ()


def encode_args(args: Mapping[str, object] | None, *, max_bytes: int = DEFAULT_MAX_ARGS_BYTES) -> str | None:
    if args is None:
        return None
    if not isinstance(args, dict):
        msg = f"arguments must be a JSON object, got {type(args).__name__}"
        raise ArgsError(msg)
    try:
        encoded = json.dumps(args)
    except (TypeError, ValueError) as exc:
        msg = "arguments are not JSON-serializable"
        raise ArgsError(msg) from exc
    if len(encoded.encode("utf-8")) > max_bytes:
        msg = f"arguments exceed the {max_bytes}-byte cap"
        raise ArgsError(msg)
    return encoded


def user_task_count() -> int | None:
    uid = os.getuid()
    proc = Path("/proc")
    if proc.is_dir():
        count = 0
        for entry in proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                if entry.stat().st_uid == uid:
                    count += sum(1 for _ in (entry / "task").iterdir())
            except OSError:
                continue
        return count
    rows = stream_proc.table()
    return sum(1 for row in rows.values() if row.uid == uid) if rows else None


def _set_limit(res: int, want: int) -> None:
    try:
        _soft, hard = resource.getrlimit(res)
        target = want if hard == resource.RLIM_INFINITY else min(want, hard)
        resource.setrlimit(res, (target, hard))
    except (ValueError, OSError):
        pass


def _preexec(limits: Limits) -> Callable[[], None]:
    nproc = None
    if limits.process_headroom is not None:
        running = user_task_count()
        nproc = None if running is None else running + limits.process_headroom

    def _in_child() -> None:  # pragma: no cover
        if limits.memory_bytes is not None:
            _set_limit(resource.RLIMIT_AS, limits.memory_bytes)
        if limits.file_size_bytes is not None:
            _set_limit(resource.RLIMIT_FSIZE, limits.file_size_bytes)
        if nproc is not None:
            _set_limit(resource.RLIMIT_NPROC, nproc)

    return _in_child


def call(
    argv: Sequence[str],
    *,
    args: Mapping[str, object] | None = None,
    env: Mapping[str, str] | None = None,
    cwd: str | os.PathLike[str] | None = None,
    timeout: float | None = None,
    limits: Limits | None = None,
    max_args_bytes: int = DEFAULT_MAX_ARGS_BYTES,
    grace: float = 5.0,
    drain: float = 2.0,
) -> Outcome:
    stdin_json = encode_args(args, max_bytes=max_args_bytes)
    preexec_fn = _preexec(limits) if limits is not None else None
    started = time.monotonic()
    proc = subprocess.Popen(
        list(argv),
        stdin=subprocess.DEVNULL if stdin_json is None else subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=dict(env) if env is not None else None,
        cwd=cwd,
        preexec_fn=preexec_fn,  # noqa: PLW1509
        start_new_session=True,
    )
    tree = cast("subprocess.Popen[bytes]", proc)
    try:
        try:
            stdout, stderr = proc.communicate(stdin_json, timeout=timeout)
        except subprocess.TimeoutExpired:
            survivors = stream_proc.stop_tree(tree, grace=grace)
            return Outcome(
                result=None,
                returncode=None,
                stderr=_read_after_stop(proc, drain),
                duration_ms=_ms_since(started),
                timed_out=True,
                survivors=survivors,
            )
        except BaseException:
            stream_proc.stop_tree(tree, grace=grace)
            raise
    finally:
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe is not None:
                with contextlib.suppress(OSError):
                    pipe.close()
    return Outcome(result=parse_result(stdout), returncode=proc.returncode, stderr=stderr, duration_ms=_ms_since(started))


def _read_after_stop(proc: subprocess.Popen[str], drain: float) -> str:
    try:
        return proc.communicate(timeout=drain)[1]
    except subprocess.TimeoutExpired as exc:
        # lossy-ok: display
        return exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")


def _ms_since(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def parse_result(stdout: str) -> dict[str, object] | None:
    for line in reversed(stdout.splitlines()):
        if line.startswith(RESULT_MARKER):
            try:
                parsed = json.loads(line[len(RESULT_MARKER) :].strip())
            except json.JSONDecodeError:
                return None
            return parsed if isinstance(parsed, dict) else None
    return None


def emit(payload: Mapping[str, object], stream: TextIO | None = None) -> None:
    out = stream if stream is not None else sys.stdout
    out.write(f"{RESULT_MARKER} {json.dumps(dict(payload))}\n")
    out.flush()


def read_args(stream: TextIO | None = None) -> dict[str, object] | None:
    source = stream if stream is not None else sys.stdin
    try:
        raw = source.read()
    except (OSError, ValueError):
        return None
    if not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        msg = "arguments on stdin are not JSON"
        raise ArgsError(msg) from exc
    if not isinstance(parsed, dict):
        msg = "arguments must be a JSON object"
        raise ArgsError(msg)
    return parsed


__all__ = [
    "DEFAULT_MAX_ARGS_BYTES",
    "RESULT_MARKER",
    "ArgsError",
    "Limits",
    "Outcome",
    "call",
    "emit",
    "encode_args",
    "parse_result",
    "read_args",
    "user_task_count",
]
