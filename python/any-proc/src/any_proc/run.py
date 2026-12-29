from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

import stream_proc

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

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


LIMITED = """
import json, os, resource, sys
for name, want in json.loads(sys.argv[1]).items():
    res = getattr(resource, name)
    try:
        hard = resource.getrlimit(res)[1]
        resource.setrlimit(res, (want if hard == resource.RLIM_INFINITY else min(want, hard), hard))
    except (ValueError, OSError):
        pass
os.execvp(sys.argv[2], sys.argv[2:])
"""


def limited(argv: Sequence[str], limits: Limits | None) -> list[str]:
    if limits is None:
        return list(argv)
    running = user_task_count() if limits.process_headroom is not None else None
    wanted = {
        "RLIMIT_AS": limits.memory_bytes,
        "RLIMIT_FSIZE": limits.file_size_bytes,
        "RLIMIT_NPROC": None if running is None or limits.process_headroom is None else running + limits.process_headroom,
    }
    caps = json.dumps({name: want for name, want in wanted.items() if want is not None})
    return [sys.executable, "-I", "-c", LIMITED, caps, *argv]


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
    started = time.monotonic()
    proc = subprocess.Popen(
        limited(argv, limits),
        stdin=subprocess.DEVNULL if stdin_json is None else subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=dict(env) if env is not None else None,
        cwd=cwd,
        start_new_session=True,
    )
    settled = False
    try:
        try:
            out, err = proc.communicate(None if stdin_json is None else stdin_json.encode(), timeout=timeout)
        except subprocess.TimeoutExpired:
            survivors = stream_proc.stop_tree(proc, grace=grace)
            settled = True
            return Outcome(
                result=None,
                returncode=None,
                stderr=_read_after_stop(proc, drain),
                duration_ms=_ms_since(started),
                timed_out=True,
                survivors=survivors,
            )
        settled = True
    finally:
        if not settled:
            stream_proc.stop_tree(proc, grace=grace)
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None:
                pipe.close()
    return Outcome(result=parse_result(_shown(out)), returncode=proc.returncode, stderr=_shown(err), duration_ms=_ms_since(started))


def _shown(raw: bytes | None) -> str:
    # lossy-ok: display
    return (raw or b"").decode("utf-8", "replace")


def _read_after_stop(proc: subprocess.Popen[bytes], drain: float) -> str:
    try:
        return _shown(proc.communicate(timeout=drain)[1])
    except subprocess.TimeoutExpired as exc:
        return _shown(exc.stderr)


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
