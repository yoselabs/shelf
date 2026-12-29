from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from any_sandbox.sbpl import ENV_EXAMPLES

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from any_sandbox.box import Box


def temp_dirs() -> tuple[str, ...]:
    return (tempfile.gettempdir(),)


BWRAP_PLACES = ("/usr/bin/bwrap", "/usr/local/bin/bwrap", "/bin/bwrap", "/run/current-system/sw/bin/bwrap")
ISOLATION = (
    "--unshare-all",
    "--cap-drop",
    "ALL",
    "--die-with-parent",
    "--new-session",
    "--ro-bind",
    "/",
    "/",
    "--dev",
    "/dev",
    "--proc",
    "/proc",
)
_EXAMPLES = frozenset(f".env.{x}" for x in ENV_EXAMPLES.split("|"))


def _present(paths: Iterable[Path]) -> list[Path]:
    return [real for real in (Path(x).resolve() for x in paths) if real.exists()]


def _within(path: Path, roots: Iterable[Path]) -> bool:
    return any(path == root or root in path.parents for root in roots)


def _is_env(name: str) -> bool:
    return name == ".env" or (name.startswith(".env.") and name not in _EXAMPLES)


def env_files(roots: Iterable[Path]) -> Iterator[Path]:
    for root in roots:
        for folder, dirs, files in root.walk():
            yield from (folder / name for name in (*dirs, *files) if _is_env(name))
            dirs[:] = [name for name in dirs if not _is_env(name)]


def _mask(path: Path) -> list[str]:
    return ["--tmpfs", str(path)] if path.is_dir() else ["--ro-bind", "/dev/null", str(path)]


def _bind(kind: str, path: Path) -> list[str]:
    return [kind, str(path), str(path)]


def bwrap_args(box: Box) -> list[str]:
    writable, frozen, reopened, hidden = (_present(x) for x in (box.writable, box.frozen, box.reopened, box.hidden))
    out = [*ISOLATION, *(("--share-net",) if box.network == "on" else ())]
    for x in temp_dirs() if box.temp else ():
        out += _bind("--bind-try", Path(x))
    for kind, paths in (("--bind", reopened), ("--ro-bind", frozen), ("--bind", writable)):
        for x in paths:
            out += _bind(kind, x)
    for x in hidden:
        out += _mask(x)
    for x in reopened:
        if _within(x, hidden):
            out += _bind("--ro-bind" if _within(x, frozen) and not _within(x, writable) else "--bind", x)
    for x in _present(env_files([*writable, *reopened])):
        out += _mask(x)
    return out
