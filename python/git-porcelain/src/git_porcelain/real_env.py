from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["LEAKS", "argv_prefix", "base", "common_of", "git_dir", "pinned"]

LEAKS: Final = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_CONFIG_PARAMETERS",
    "GIT_PREFIX",
)
_GITDIR_FILE: Final = re.compile(r"gitdir:\s*(.+)")


def base(source: Mapping[str, str], extra: Mapping[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in source.items() if k not in LEAKS}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    env["LC_ALL"] = "C"
    env.update(extra or {})
    return env


def git_dir(checkout: Path) -> Path | None:
    entry = checkout / ".git"
    if entry.is_dir():
        return entry
    try:
        text = entry.read_text(encoding="utf-8", errors="replace")  # lossy-ok: parse
    except OSError:
        return None
    found = _GITDIR_FILE.match(text.strip())
    return (checkout / found[1].strip()).resolve() if found else None


def common_of(gitdir: Path) -> Path:
    try:
        pointer = (gitdir / "commondir").read_text(encoding="utf-8").strip()
    except OSError:
        return gitdir
    return (gitdir / pointer).resolve()


def pinned(checkout: Path) -> dict[str, str]:
    found = git_dir(checkout)
    return {} if found is None else {"GIT_DIR": str(found), "GIT_WORK_TREE": str(checkout)}


def argv_prefix(checkout: Path, pin: Mapping[str, str]) -> list[str]:
    safe = {str(checkout)}
    if "GIT_DIR" in pin:
        safe.add(str(common_of(Path(pin["GIT_DIR"]))))
    args = ["git", "-C", str(checkout)]
    for path in sorted(safe):
        args += ["-c", f"safe.directory={path}"]
    return args
