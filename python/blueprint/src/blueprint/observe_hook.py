from __future__ import annotations

import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

__all__ = ["env_for", "prepare"]

LOG = "BLUEPRINT_OBSERVE_LOG"
ROOTS = "BLUEPRINT_OBSERVE_ROOTS"

_HOOK = r"""
import atexit, os, sys, tempfile

_log = os.environ.get("BLUEPRINT_OBSERVE_LOG")
_roots = tuple(dict.fromkeys(r.rstrip("/") for r in os.environ.get("BLUEPRINT_OBSERVE_ROOTS", "").split(os.pathsep) if r))
_folder = os.path.dirname(_log) if _log else ""
_quiet = tuple(
    p.rstrip("/") + "/"
    for p in {sys.prefix, sys.base_prefix, sys.exec_prefix, "/proc", "/sys", "/dev", _folder}
    if p
)
_SPAWN = {"subprocess.Popen", "os.posix_spawn", "os.system"}
_seen = {}
_busy = [False]
_fd = None


def _add(kind, value):
    _seen.setdefault(kind, set()).add(value)


def _within(path):
    return any(path == r or path.startswith(r + "/") for r in _roots)


def _canon(raw):
    try:
        path = os.fsdecode(raw)
    except TypeError:
        return None
    if not os.path.isabs(path):
        try:
            path = os.path.join(os.getcwd(), path)
        except OSError:
            return None
    return os.path.normpath(path)


def _note(kind, raw, real=True):
    if _busy[0]:
        return
    _busy[0] = True
    try:
        path = _canon(raw)
        if path is None:
            return
        resolved = os.path.realpath(path) if real else path
        for candidate in (resolved, path):
            if _within(candidate):
                _add(kind, candidate)
                return
        if not (resolved + "/").startswith(_quiet) and not (path + "/").startswith(_quiet):
            _add(kind, resolved)
    except (OSError, ValueError):
        _add("x", "unreadable path")
    finally:
        _busy[0] = False


def _recorded(env):
    if env is None:
        return True
    try:
        return _folder in str(env.get("PYTHONPATH", "")) and "BLUEPRINT_OBSERVE_LOG" in env
    except (AttributeError, TypeError):
        return False


_OWN_PREFIX = ("GATE_", "COVERAGE_", "BLUEPRINT_OBSERVE_")
_OWN = frozenset({"PWD", "OLDPWD", "PYTEST_CURRENT_TEST", "PYTHONPATH", "_"})


def _holds_root(env):
    if env is None:
        return False
    try:
        mine = [(os.fsdecode(k), os.fsdecode(v)) for k, v in env.items()]
        return any(r in v for k, v in mine if k not in _OWN and not k.startswith(_OWN_PREFIX) for r in _roots)
    except (AttributeError, TypeError, ValueError):
        return True


def _launched(event, args):
    popen = event == "subprocess.Popen"
    cwd = args[2] if popen and len(args) > 2 and args[2] else os.getcwd()
    env = args[3] if popen and len(args) > 3 else args[2] if event == "os.posix_spawn" and len(args) > 2 else None
    exe, argv = args[0], args[1]
    words = [os.fsdecode(a) for a in argv][1:65] if isinstance(argv, (list, tuple)) else []
    flags = (str(int(_recorded(env))), str(int(_holds_root(env))))
    return "\t".join((os.fsdecode(cwd), *flags, os.fsdecode(exe) if exe else "", " ".join(words)))


_TOOLS = ("/importlib/metadata/", "/_pytest/", "/pluggy/", "/coverage/", "/pkgutil.py", "/pkg_resources/")


def _hook(event, args):
    if event == "open":
        if args and isinstance(args[0], (str, bytes, os.PathLike)):
            if not (len(args) > 2 and isinstance(args[2], int) and args[2] & os.O_ACCMODE == os.O_WRONLY):
                _note("r", args[0])
    elif event == "sqlite3.connect":
        _note("r", args[0])
    elif event in ("os.listdir", "os.scandir"):
        if args and isinstance(args[0], (str, bytes, os.PathLike)):
            caller = sys._getframe(1).f_code.co_filename
            importing = caller.startswith("<frozen importlib") or any(part in caller for part in _TOOLS)
            _note("i" if importing else "d", args[0])
    elif event in _SPAWN or event.startswith("os.exec"):
        try:
            _add("p", f"{os.getcwd()}\t0\t0\tsh\t-c" if event == "os.system" else _launched(event, args))
        except (TypeError, ValueError, IndexError, OSError):
            _add("x", "undecodable program start")
    elif event == "ctypes.call_function":
        _add("x", "a native function was called through ctypes")


def _by_tool():
    frame = sys._getframe(2)
    for _ in range(8):
        if frame is None:
            return False
        name = frame.f_code.co_filename
        if name.startswith("<frozen importlib") or any(part in name for part in _TOOLS):
            return True
        frame = frame.f_back
    return False


def _wrap(name):
    real = getattr(os, name)

    def seen(path, *args, **kwargs):
        if isinstance(path, (str, bytes, os.PathLike)):
            _note("q" if _by_tool() else "e", path, real=False)
        return real(path, *args, **kwargs)

    setattr(os, name, seen)
    for table in (os.supports_dir_fd, os.supports_follow_symlinks, os.supports_fd, os.supports_effective_ids):
        if real in table:
            table.add(seen)


def _write():
    if _fd is None:
        return
    for entry in sys.path:
        _note("i", entry or os.getcwd(), real=False)
    out = [f"b\t{os.getpid()}"]
    for kind, items in _seen.items():
        out += [f"{kind}\t{item}" for item in sorted(items) if "\n" not in item]
    out.append(f"z\t{os.getpid()}")
    try:
        os.write(_fd, ("\n".join(out) + "\n").encode("utf-8", "surrogateescape"))
    except OSError:
        pass


if _log and _roots:
    try:
        _fd = os.open(_log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        os.write(_fd, f"b\t{os.getpid()}\n".encode())
    except OSError:
        _fd = None
    if _fd is not None:
        for _name in ("stat", "lstat", "access", "readlink"):
            _wrap(_name)
        sys.addaudithook(_hook)
        atexit.register(_write)
"""


def prepare(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sitecustomize.py").write_text(_HOOK, encoding="utf-8")
    return folder


def env_for(folder: Path, env: Mapping[str, str], roots: Sequence[Path]) -> dict[str, str]:
    existing = env.get("PYTHONPATH", "")
    return {
        **env,
        "PYTHONPATH": f"{folder}{os.pathsep}{existing}" if existing else str(folder),
        LOG: str(folder / "observed.log"),
        ROOTS: os.pathsep.join(dict.fromkeys(str(root) for root in roots)),
    }
