"""The session spec, ``.config/dev.toml``: what a repo writes, and everything the loader refuses before anything starts."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Final

from any_dev.errors import DevError
from any_dev.handoff import FD

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

PORT: Final = "{port}"
SPEC_PATH = ".config/dev.toml"
START_TIMEOUT = 30.0
BEFORE_TIMEOUT = 300.0
IDLE_S = 7200.0  # an agent-started session that nobody asks about for 2 hours stops itself
LOOPBACK = "127.0.0.1"

# Measured (any-dev README, 6c): `pnpm exec` starts its command with descriptors 0-2 only, so a `{fd}` behind it never arrives.
# npx is the same launcher family; npm, yarn and a bare `node` server were not measured and are not refused.
_NODE_LAUNCHERS = frozenset({"pnpm", "npx"})
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
_HOST_TRUE = re.compile(r"\bhost\s*[:=]\s*true\b", re.IGNORECASE)


class SpecError(DevError, ValueError):
    """The spec is refused; the message names the service and the rule."""


@dataclass(frozen=True)
class Service:
    """One command the session runs. ``listen`` is ``"fd"`` (an inherited socket), ``"port"`` (a number in argv) or ``"none"``.

    A ``"none"`` service is a worker: it has no address, so it has no ``ready`` path either (``ready`` is None).
    """

    name: str
    cwd: str
    command: tuple[str, ...]
    listen: str
    ready: str | None
    needs: tuple[str, ...]
    primary: bool
    start_timeout: float
    env_pass: tuple[str, ...]
    restart_on: tuple[str, ...] = ()

    @property
    def env_name(self) -> str:
        """``DEV_<NAME>_URL``: what a service that ``needs`` this one is given."""
        return url_variable(self.name)


@dataclass(frozen=True)
class Spec:
    """The services in start order (``needs`` before the service that needs them) and the session-wide options."""

    services: tuple[Service, ...]
    before: tuple[str, ...]
    max_rss_mb: int | None


def load_spec(path: Path) -> Spec:
    """Read and validate ``path``; raises :class:`SpecError` for a refused spec, ``OSError`` for an unreadable one."""
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        msg = f"{path}: not valid TOML: {exc}"
        raise SpecError(msg) from exc
    _only_keys(raw, {"service", "session"}, "the file")
    session = _table(raw.get("session", {}), "[session]")
    _only_keys(session, {"before", "max_rss_mb"}, "[session]")
    rows = raw.get("service", [])
    if not isinstance(rows, list) or not rows:
        msg = "no [[service]] declared"
        raise SpecError(msg)
    services = _in_start_order([_service(_table(row, "[[service]]")) for row in rows])
    if sum(s.primary for s in services) > 1:
        msg = "more than one service is primary"
        raise SpecError(msg)
    return Spec(services, _argv(session.get("before", []), "[session] before"), _max_rss(session.get("max_rss_mb")))


def _service(row: Mapping[str, object]) -> Service:
    name = row.get("name")
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        msg = f"a service needs a name of letters, digits, - and _ (got {name!r})"
        raise SpecError(msg)
    _only_keys(row, {"name", "cwd", "command", "ready", "needs", "primary", "start_timeout", "env_pass", "restart_on"}, f"service {name}")
    command = _argv(row.get("command"), f"service {name}: command")
    if not command:
        msg = f"service {name}: command is empty"
        raise SpecError(msg)
    listen = _refuse_command(name, command)
    ready = _ready(name, row.get("ready"), listen)
    primary = _flag(row.get("primary", False), f"service {name}: primary")
    if primary and listen == "none":
        msg = f"service {name}: a service with no {FD} or {PORT} has no address to open, so it cannot be primary"
        raise SpecError(msg)
    return Service(
        name=name,
        cwd=_cwd(name, row.get("cwd", ".")),
        command=command,
        listen=listen,
        ready=ready,
        needs=_names(row.get("needs", []), f"service {name}: needs"),
        primary=primary,
        start_timeout=_seconds(row.get("start_timeout", START_TIMEOUT), f"service {name}: start_timeout"),
        env_pass=_names(row.get("env_pass", []), f"service {name}: env_pass"),
        restart_on=_globs(row.get("restart_on", []), f"service {name}: restart_on"),
    )


def _ready(name: str, value: object, listen: str) -> str | None:
    if listen == "none":
        if value is not None:
            msg = (
                f"service {name}: the command has neither {FD} nor {PORT}, so there is no address to probe; drop ready (or add one of them)"
            )
            raise SpecError(msg)
        return None
    if not isinstance(value, str) or not value.startswith("/") or "://" in value or "localhost" in value.lower():
        msg = f"service {name}: ready must be a path starting with / (the address is always {LOOPBACK}), got {value!r}"
        raise SpecError(msg)
    return value


def _refuse_command(name: str, command: tuple[str, ...]) -> str:
    """Raise unless ``command`` can only listen on the held ``127.0.0.1`` address; returns its ``listen`` mode."""
    fd, port = any(FD in part for part in command), any(PORT in part for part in command)
    if fd and port:
        msg = f"service {name}: the command takes one of {FD} (an inherited socket) or {PORT} (a number), not both: {' '.join(command)}"
        raise SpecError(msg)
    for part in command:
        if "localhost" in part.lower():
            msg = f"service {name}: the word localhost is refused (it tries ::1 first and can reach another process); spell {LOOPBACK}"
            raise SpecError(msg)
        if "0.0.0.0" in part or _HOST_TRUE.search(part):
            msg = f"service {name}: binding beyond {LOOPBACK} is refused: {part}"
            raise SpecError(msg)
    _refuse_host(name, command)
    if fd and PurePosixPath(command[0]).name in _NODE_LAUNCHERS:
        msg = f"service {name}: {command[0]} drops the inherited descriptor (node closes every descriptor above 2); use {PORT}"
        raise SpecError(msg)
    return "fd" if fd else "port" if port else "none"


def _refuse_host(name: str, command: tuple[str, ...]) -> None:
    for index, part in enumerate(command):
        if part == "--host":
            value = command[index + 1] if index + 1 < len(command) else ""
            if value.startswith("-") or not value:
                msg = f"service {name}: a bare --host listens on every address; write --host {LOOPBACK}"
                raise SpecError(msg)
        elif part.startswith("--host="):
            value = part.removeprefix("--host=")
        else:
            continue
        if value != LOOPBACK:
            msg = f"service {name}: --host must be {LOOPBACK}, got {value!r}"
            raise SpecError(msg)


def _in_start_order(services: list[Service]) -> tuple[Service, ...]:
    by_name = {s.name: s for s in services}
    if len(by_name) != len(services):
        msg = "two services share a name"
        raise SpecError(msg)
    env_names: dict[str, str] = {}
    for s in services:
        if (other := env_names.setdefault(s.env_name, s.name)) != s.name:
            msg = f"services {other} and {s.name} would both be {s.env_name}"
            raise SpecError(msg)
        for need in s.needs:
            if need not in by_name or need == s.name:
                msg = f"service {s.name}: needs {need}, which is not another service"
                raise SpecError(msg)
            if by_name[need].listen == "none":
                msg = f"service {s.name}: needs {need}, which has no address (no {FD} or {PORT}) to hand over"
                raise SpecError(msg)
    ordered: list[Service] = []
    while len(ordered) < len(services):
        done = {s.name for s in ordered}
        ready = [s for s in services if s.name not in done and set(s.needs) <= done]
        if not ready:
            msg = f"needs form a cycle among {sorted(set(by_name) - done)}"
            raise SpecError(msg)
        ordered.append(ready[0])
    return tuple(ordered)


def url_variable(name: str) -> str:
    """``DEV_<NAME>_URL`` for the service ``name``."""
    return f"DEV_{re.sub(r'[^A-Za-z0-9]', '_', name).upper()}_URL"


def _cwd(name: str, value: object) -> str:
    if not isinstance(value, str) or PurePosixPath(value).is_absolute() or ".." in PurePosixPath(value).parts:
        msg = f"service {name}: cwd is a folder inside the worktree, relative and without .. (got {value!r})"
        raise SpecError(msg)
    return value


def _argv(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(p, str) and p for p in value):
        msg = f"{where} must be a list of non-empty strings"
        raise SpecError(msg)
    return tuple(value)


def _names(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(p, str) and p for p in value):
        msg = f"{where} must be a list of names"
        raise SpecError(msg)
    return tuple(value)


def _globs(value: object, where: str) -> tuple[str, ...]:
    patterns = _names(value, where)
    for pattern in patterns:
        path = PurePosixPath(pattern)
        if path.is_absolute() or ".." in path.parts:
            msg = f"{where}: {pattern!r} must be a glob relative to the worktree, without .."
            raise SpecError(msg)
    return patterns


def _flag(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        msg = f"{where} must be true or false"
        raise SpecError(msg)
    return value


def _seconds(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        msg = f"{where} must be a number of seconds above 0"
        raise SpecError(msg)
    return float(value)


def _max_rss(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        msg = "[session] max_rss_mb must be a whole number of megabytes, 1 or more"
        raise SpecError(msg)
    return value


def _table(value: object, where: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        msg = f"{where} must be a table"
        raise SpecError(msg)
    return value


def _only_keys(table: Mapping[str, object], allowed: set[str] | Sequence[str], where: str) -> None:
    if unknown := sorted(set(table) - set(allowed)):
        msg = f"{where}: unknown key {', '.join(unknown)} (known: {', '.join(sorted(allowed))})"
        raise SpecError(msg)
