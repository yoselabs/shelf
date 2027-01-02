from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

_ATTEMPTS = 3
_MAX_TIMEOUT = 300
_MAX_BACKOFF = 5
_SYNC_FRESHNESS = 120


def _sync_read(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        return {"status": "failed", "last_failure": f"cannot read sync status: {exc}"}
    return data if isinstance(data, dict) else {}


def _sync_write(path: Path, data: dict[str, object]) -> None:
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(data) + "\n", encoding="utf-8")
    temp.replace(path)


def _sync_command(argv: list[str], timeout: float) -> tuple[int, str]:
    try:
        return _sync_transport(argv, timeout)
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"
    except OSError as exc:
        return 127, str(exc)


def _sync_transport(argv: list[str], timeout: float) -> tuple[int, str]:
    with subprocess.Popen(
        argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True
    ) as child:
        try:
            output, _ = child.communicate(timeout=timeout)
            return child.returncode, output.decode("utf-8", "backslashreplace").strip()
        finally:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                child.poll()
            child.wait()


def _sync_alias() -> Path:
    result = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True,
        text=True,
        timeout=1,
        check=True,
    )
    key = hashlib.sha256(os.environ.get("BEADS_DIR", "").encode()).hexdigest()[:16]
    return Path(result.stdout.strip()) / f"blueprint-sync-{key}.json"


def _sync_status(alias: Path) -> None:
    state = _sync_read(alias)
    status = state.get("status", "pending")
    if status == "failed":
        sys.stdout.write(f"beads-sync: last sync failed: {state.get('last_failure')}; retry scheduled\n")
    elif status == "pending":
        sys.stdout.write("beads-sync: task sync pending\n")


def _sync_runtime(alias: Path, timeout: float) -> Path | None:
    if alias.is_symlink() and (known := alias.resolve()).parent.is_dir():
        return known
    code, output = _sync_command(["bd", "--readonly", "where"], timeout)
    database = next((line.strip().removeprefix("database: ") for line in output.splitlines() if line.strip().startswith("database: ")), "")
    if code or not database:
        return None
    db = Path(database).resolve()
    return db.parent / ".blueprint-sync" / f"{db.name}.json"


def _sync_fingerprint(database: Path) -> str:
    stamps: list[tuple[str, int, str]] = []
    for path in sorted(database.glob("*/.dolt/noms/" + "v" * 32)):
        stat = path.stat()
        stamps.append((str(path.relative_to(database)), stat.st_size, str(stat.st_ino)))
    for path in sorted(database.glob("*/.dolt/noms/manifest")):
        content = path.read_bytes()
        stamps.append((str(path.relative_to(database)), len(content), hashlib.sha256(content).hexdigest()))
    return hashlib.sha256(json.dumps(stamps).encode()).hexdigest() if stamps else ""


def _sync_is_fresh(state: dict[str, object], fingerprint: str, now: float) -> bool:
    succeeded = state.get("last_success")
    return (
        state.get("status") == "success"
        and isinstance(succeeded, (int, float))
        and 0 <= now - succeeded < _SYNC_FRESHNESS
        and bool(fingerprint)
        and state.get("fingerprint") == fingerprint
    )


def _sync_worker(alias: Path, timeout: float, backoff: float) -> None:
    state_file = _sync_runtime(alias, timeout)
    if state_file is None:
        _sync_write(alias, {"status": "failed", "last_failure": "database discovery failed", "attempt_time": time.time()})
        return
    runtime = state_file.parent
    database = runtime.parent / state_file.stem
    runtime.mkdir(exist_ok=True)
    (runtime / ".gitignore").write_text("*\n", encoding="utf-8")
    request = state_file.with_suffix(".request")
    request.touch()
    link = alias.with_name(f"{alias.name}.{os.getpid()}.link")
    link.symlink_to(state_file)
    link.replace(alias)
    with state_file.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.stderr.write("beads-sync: another worker owns this database; sync requested\n")
            return
        state = _sync_read(state_file)
        code = 0
        for attempt in range(_ATTEMPTS):
            started = time.time()
            requested = request.stat().st_mtime_ns
            fingerprint = _sync_fingerprint(database)
            if _sync_is_fresh(state, fingerprint, started) and request.stat().st_mtime_ns == requested:
                state["next_retry"] = None
                _sync_write(state_file, state)
                return
            state.update(status="pending", attempt_time=started, next_retry=None)
            _sync_write(state_file, state)
            code, output = _sync_command(["bd", "sync"], timeout)
            if code == 0:
                state.update(last_success=time.time(), status="success", fingerprint=fingerprint)
                synced = _sync_fingerprint(database)
                if request.stat().st_mtime_ns == requested:
                    state["fingerprint"] = synced
                    _sync_write(state_file, state)
                    return
            else:
                reason = {2: "merge conflict", 3: "push race or busy writer", 4: "stuck working set"}.get(code, "transport failure")
                state.update(last_failure=f"{reason}: exit {code}: {output[-2000:]}", failure_time=time.time(), status="pending")
            if attempt < _ATTEMPTS - 1:
                delay = backoff * 2**attempt
                state["next_retry"] = time.time() + delay
                _sync_write(state_file, {**state, "status": "pending"})
                time.sleep(delay)
        state.update(status="failed" if code else "pending", next_retry=None)
        _sync_write(state_file, state)


def _sync_schedule(timeout: float, backoff: float, *, status: bool) -> None:
    alias = _sync_alias()
    if status:
        _sync_status(alias)
    with alias.with_suffix(".log").open("ab") as log:
        subprocess.Popen(
            [sys.executable, "-m", "any_tasks.sync", "--worker", str(alias), "--timeout", str(timeout), "--backoff", str(backoff)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=log,
            start_new_session=True,
            close_fds=True,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Schedule bounded detached task sync.")
    parser.add_argument("--status", action="store_true", help="report failed or pending task sync")
    parser.add_argument("--timeout", type=float, default=90, help="seconds per attempt, at most 300")
    parser.add_argument("--backoff", type=float, default=2, help="initial retry delay, at most 5 seconds")
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not 0 < args.timeout <= _MAX_TIMEOUT or not 0 <= args.backoff <= _MAX_BACKOFF:
        parser.error("timeout must be in (0, 300] and backoff in [0, 5]")
    os.environ["BD_DISABLE_METRICS"] = "1"
    try:
        if args.worker:
            _sync_worker(args.worker, args.timeout, args.backoff)
        else:
            _sync_schedule(args.timeout, args.backoff, status=args.status)
    except (OSError, subprocess.SubprocessError) as exc:
        if args.worker:
            _sync_write(args.worker, {"status": "failed", "last_failure": str(exc), "attempt_time": time.time()})
        sys.stderr.write(f"beads-sync: could not schedule task sync: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
