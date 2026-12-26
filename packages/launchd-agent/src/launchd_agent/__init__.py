from __future__ import annotations

import os
import plistlib
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from child_env import NotFound, find

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

LAUNCHD_PATH = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")
LAUNCHCTL_TIMEOUT_S = 30.0
EXIT_TIMEOUT = 124


class LaunchdError(RuntimeError):
    pass


class LaunchctlResult(Protocol):
    returncode: int


class Launchctl(Protocol):
    def __call__(self, cmd: list[str]) -> LaunchctlResult: ...


@dataclass(frozen=True)
class LoginItemStatus:
    label: str
    plist_path: Path
    installed: bool
    loaded: bool


def run_launchctl(cmd: list[str], timeout: float = LAUNCHCTL_TIMEOUT_S) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, EXIT_TIMEOUT, "", f"{cmd[0]}: no answer in {timeout:g}s")


def user_agents_dir(home: Path) -> Path:
    return home / "Library" / "LaunchAgents"


def domain() -> str:
    return f"gui/{os.getuid()}"


def plist_path(label: str, agents_dir: Path) -> Path:
    return agents_dir / f"{label}.plist"


def launch_path(tools: Sequence[str], env: Mapping[str, str]) -> str:
    folders: list[str] = []
    for tool in tools:
        try:
            found = find(tool, env).path
        except NotFound:
            continue
        folder = str(found.parent)
        if folder not in folders and folder not in LAUNCHD_PATH:
            folders.append(folder)
    return ":".join([*folders, *LAUNCHD_PATH])


def render_plist(
    *,
    label: str,
    argv: Sequence[str],
    env: Mapping[str, str],
    log_path: Path,
    working_dir: Path | None = None,
    run_at_load: bool = True,
    keep_alive: bool = True,
    process_type: str = "Interactive",
) -> str:
    doc: dict[str, object] = {
        "Label": label,
        "ProgramArguments": list(argv),
    }
    if working_dir is not None:
        doc["WorkingDirectory"] = str(working_dir)
    doc |= {
        "EnvironmentVariables": dict(env),
        "RunAtLoad": run_at_load,
        "KeepAlive": keep_alive,
        "StandardOutPath": str(log_path),
        "StandardErrorPath": str(log_path),
        "ProcessType": process_type,
    }
    return plistlib.dumps(doc).decode()


def install(
    *,
    label: str,
    argv: Sequence[str],
    env: Mapping[str, str],
    log_path: Path,
    agents_dir: Path,
    working_dir: Path | None = None,
    run_launchctl: Launchctl = run_launchctl,
) -> Path:
    doc = render_plist(label=label, argv=argv, env=env, log_path=log_path, working_dir=working_dir)
    agents_dir.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    path = plist_path(label, agents_dir)
    path.write_text(doc, encoding="utf-8")
    result = run_launchctl(["launchctl", "bootstrap", domain(), str(path)])
    if result.returncode != 0:
        path.unlink(missing_ok=True)
        msg = f"launchctl bootstrap refused {label} (exit {result.returncode})"
        raise LaunchdError(msg)
    return path


def uninstall(label: str, *, agents_dir: Path, run_launchctl: Launchctl = run_launchctl) -> bool:
    path = plist_path(label, agents_dir)
    if not path.exists():
        return False
    run_launchctl(["launchctl", "bootout", f"{domain()}/{label}"])
    path.unlink(missing_ok=True)
    return True


def status(label: str, *, agents_dir: Path, run_launchctl: Launchctl = run_launchctl) -> LoginItemStatus:
    path = plist_path(label, agents_dir)
    loaded = run_launchctl(["launchctl", "print", f"{domain()}/{label}"]).returncode == 0
    return LoginItemStatus(label=label, plist_path=path, installed=path.exists(), loaded=loaded)


__all__ = [
    "EXIT_TIMEOUT",
    "LAUNCHCTL_TIMEOUT_S",
    "LAUNCHD_PATH",
    "Launchctl",
    "LaunchctlResult",
    "LaunchdError",
    "LoginItemStatus",
    "domain",
    "install",
    "launch_path",
    "plist_path",
    "render_plist",
    "run_launchctl",
    "status",
    "uninstall",
    "user_agents_dir",
]
