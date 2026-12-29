from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Mapping

PLUGIN_DATA_ENV = "CLAUDE_PLUGIN_DATA"

Kind = Literal["config", "state", "cache", "data"]

_KINDS = {
    "config": ("XDG_CONFIG_HOME", ".config"),
    "state": ("XDG_STATE_HOME", ".local/state"),
    "cache": ("XDG_CACHE_HOME", ".cache"),
    "data": ("XDG_DATA_HOME", ".local/share"),
}


def config_dir(app: str, *, env: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    return _xdg("config", app, env=env, home=home)


def state_dir(app: str, *, env: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    return _xdg("state", app, env=env, home=home)


def cache_dir(app: str, *, env: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    return _xdg("cache", app, env=env, home=home)


def data_dir(app: str, *, env: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    return _xdg("data", app, env=env, home=home)


def plugin_dir(kind: Kind, app: str, *, env: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    _check_app(app)
    plugin = plugin_data_dir(env)
    return plugin / kind if plugin is not None else _xdg(kind, app, env=env, home=home)


def ensure(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def tool_home(tool: str, env_var: str | None = None, *, env: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    _check_app(tool, "tool")
    values = os.environ if env is None else env
    named = values.get(env_var) if env_var else None
    return Path(named) if named else (Path.home() if home is None else home) / f".{tool}"


def plugin_data_dir(env: Mapping[str, str] | None = None) -> Path | None:
    return _absolute((os.environ if env is None else env).get(PLUGIN_DATA_ENV))


def _xdg(kind: Kind, app: str, *, env: Mapping[str, str] | None, home: Path | None) -> Path:
    _check_app(app)
    variable, fallback = _KINDS[kind]
    base = _absolute((os.environ if env is None else env).get(variable)) or (Path.home() if home is None else home) / fallback
    return base / app


def _absolute(value: str | None) -> Path | None:
    if value and Path(value).is_absolute():
        return Path(value)
    return None


def _check_app(app: str, what: str = "app") -> None:
    if not app or app in {".", ".."} or "/" in app or "\0" in app:
        msg = f"{what} must be a single folder name, got {app!r}"
        raise ValueError(msg)


__all__ = [
    "PLUGIN_DATA_ENV",
    "Kind",
    "cache_dir",
    "config_dir",
    "data_dir",
    "ensure",
    "plugin_data_dir",
    "plugin_dir",
    "state_dir",
    "tool_home",
]
