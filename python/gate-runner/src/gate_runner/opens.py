from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

_HOOK = """\
import atexit, os, sys

_log = os.environ.get("GATE_OPENS_LOG")
_roots = tuple(r.rstrip("/") + "/" for r in os.environ.get("GATE_READS_ROOT", "").split(os.pathsep) if r)
_n = {"open": 0, "spawn": 0}
_SPAWN = {"subprocess.Popen", "os.posix_spawn", "os.fork", "os.system"}
_seen = {"r": set(), "d": set(), "s": set(), "p": set()}


def _inside(path):
    try:
        path = os.fsdecode(path)
    except TypeError as exc:
        sys.stderr.write(f"gate opens: cannot decode path; omitted: {exc}\\n")
        return None
    if not os.path.isabs(path):
        path = os.path.join(os.getcwd(), path)
    return path if (path + "/").startswith(_roots) else None


def _spawned(event, args):
    if event == "os.system":
        return "sh\\t-c"
    exe, argv = args[0], args[1]
    argv = [os.fsdecode(a) for a in argv][1:5] if isinstance(argv, (list, tuple)) else []
    return f"{os.fsdecode(exe) if exe else ''}\\t{' '.join(argv)}"


def _recorded_env(env):
    try:
        return env is None or "GATE_OPENS_LOG" in env or b"GATE_OPENS_LOG" in env
    except TypeError:
        return False


def _launched(event, args):
    popen = event == "subprocess.Popen"
    cwd = args[2] if popen and len(args) > 2 and args[2] else os.getcwd()
    env = args[3] if popen and len(args) > 3 else args[2] if event == "os.posix_spawn" and len(args) > 2 else None
    exe, argv = args[0], args[1]
    argv = [os.fsdecode(a) for a in argv][1:9] if isinstance(argv, (list, tuple)) else []
    return f"{os.fsdecode(cwd)}\t{int(_recorded_env(env))}\t{os.fsdecode(exe) if exe else ''}\t{' '.join(argv)}"


def _importing():
    frame = sys._getframe(2)
    for _ in range(8):
        if frame is None:
            return False
        if frame.f_code.co_filename.startswith("<frozen importlib"):
            return True
        frame = frame.f_back
    return False


def _hook(event, args):
    if event == "open":
        if isinstance(args[0], (str, bytes, os.PathLike)):
            _n["open"] += 1
            if _roots and not (len(args) > 2 and isinstance(args[2], int) and args[2] & os.O_ACCMODE == os.O_WRONLY):
                found = _inside(args[0])
                if found:
                    _seen["r"].add(found)
    elif event in _SPAWN or event.startswith("os.exec"):
        _n["spawn"] += 1
        if _roots and event != "os.fork":
            try:
                _seen["s"].add(_spawned(event, args))
                _seen["p"].add(f"{os.getcwd()}\t0\tsh\t-c" if event == "os.system" else _launched(event, args))
            except (TypeError, ValueError, IndexError) as exc:
                sys.stderr.write(f"gate opens: cannot decode spawn; using unknown command: {exc}\\n")
                _seen["s"].add("?\\t")
    elif _roots and event in ("os.listdir", "os.scandir") and args and isinstance(args[0], (str, bytes, os.PathLike)):
        found = _inside(args[0])
        if found and not _importing():  # the import system lists folders to find a module: not a read of the folder
            _seen["d"].add(found)


def _write():
    try:
        with open(_log, "a") as out:
            out.write(f"{os.getpid()} {_n['open']} {_n['spawn']}\\n")
    except OSError as exc:
        sys.stderr.write(f"gate opens: {_log}: cannot write counts: {exc}\\n")
    reads = os.environ.get("GATE_READS_LOG")
    if _roots and reads:
        try:
            with open(reads, "a") as out:
                for kind, items in _seen.items():
                    for item in sorted(items):
                        if "\\n" not in item:
                            out.write(f"{kind}\\t{item}\\n")
        except OSError as exc:
            sys.stderr.write(f"gate opens: {reads}: cannot write reads: {exc}\\n")


if _log:
    sys.addaudithook(_hook)
    atexit.register(_write)
"""


@dataclass(frozen=True)
class Opens:
    step: str
    opens: int
    spawns: int
    pythons: int


def prepare(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sitecustomize.py").write_text(_HOOK, encoding="utf-8")
    return folder


def env_for(step: str, folder: Path, env: Mapping[str, str]) -> dict[str, str]:
    existing = env.get("PYTHONPATH", "")
    return {
        **env,
        "PYTHONPATH": f"{folder}{os.pathsep}{existing}" if existing else str(folder),
        "GATE_OPENS_LOG": str(folder / f"{step}.opens"),
        "GATE_READS_LOG": str(folder / f"{step}.reads"),
    }


def collect(folder: Path, steps: Sequence[str]) -> list[Opens]:
    found = []
    for step in steps:
        log = folder / f"{step}.opens"
        rows: list[list[str]] = [line.split() for line in log.read_text(encoding="utf-8").splitlines()] if log.is_file() else []
        counts: list[tuple[int, int]] = []
        for line, row in enumerate(rows, 1):
            if len(row) == 3 and row[1].isdecimal() and row[2].isdecimal():
                counts.append((int(row[1]), int(row[2])))
            else:
                logging.getLogger(__name__).warning("%s:%s: invalid process/open/spawn counts %r; omitted", log, line, row)
        found.append(Opens(step, sum(o for o, _ in counts), sum(s for _, s in counts), len(counts)))
    return sorted(found, key=lambda o: (-o.opens, o.step))


def lines(counts: Sequence[Opens], *, top: int = 5) -> list[str]:
    shown = [f"gate opens: {c.step} {c.opens} opens · {c.spawns} spawns · {c.pythons} python procs" for c in counts[:top]]
    return [*shown, "gate opens: python processes only (no `-I`, none killed by a signal); ruff, git, uv and just are not counted"]
