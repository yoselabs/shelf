from __future__ import annotations

import contextlib
import datetime as dt
import json
import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from app_dirs import cache_dir, tool_home
from atomic_io import atomic_replace_bytes

if TYPE_CHECKING:
    from collections.abc import Mapping


def _refreshed(raw: bytes) -> dt.datetime | None:
    stamp = json.loads(raw).get("last_refresh")
    if not isinstance(stamp, str):
        return None
    at = dt.datetime.fromisoformat(stamp)
    return at if at.tzinfo else at.replace(tzinfo=dt.UTC)


def _newer(used: Path, fresh: bytes, real: Path) -> bool:
    try:
        new, old = _refreshed(fresh), _refreshed(real.read_bytes())
    except FileNotFoundError:
        return True
    except (ValueError, AttributeError):
        new = old = None
    if new is not None and old is not None:
        return new > old
    return used.stat().st_mtime > real.stat().st_mtime


def keep_refreshed_login(used: Path, real: Path) -> bool:
    if used.is_symlink() or not used.is_file():
        return False
    fresh = used.read_bytes()
    try:
        if not isinstance(json.loads(fresh), dict):
            return False
    except ValueError:
        return False
    if not _newer(used, fresh, real):
        return False
    atomic_replace_bytes(real, fresh)
    return True


class CodexOverlay:
    def __init__(self, real_home: Path, root: Path, *, sessions: bool = True) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(prefix="codex-exec-", dir=root))
        self._login = real_home / "auth.json"
        try:
            (self.root / "auth.json").symlink_to(self._login)
            for name in ("sessions", "archived_sessions") if sessions else ():
                target = real_home / name
                target.mkdir(parents=True, exist_ok=True)
                (self.root / name).symlink_to(target, target_is_directory=True)
        except BaseException:
            self.cleanup()
            raise

    def cleanup(self) -> None:
        try:
            with contextlib.suppress(OSError):
                keep_refreshed_login(self.root / "auth.json", self._login)
        finally:
            shutil.rmtree(self.root, ignore_errors=True)


class CodexHomes:
    def __init__(self, own: Path | None, generated: Path | None) -> None:
        if own is not None and not own.is_absolute():
            msg = f"Codex home must be absolute: {own}"
            raise ValueError(msg)
        self.pin: dict[str, str] = {"CODEX_HOME": str(own)} if own is not None else {}
        self.generated = generated

    def launch(self, env: Mapping[str, str]) -> Path:
        env = {**env, **self.pin}
        home = tool_home("codex", "CODEX_HOME", env=env, home=_user(env))
        if self.pin:
            home.mkdir(parents=True, exist_ok=True)
        return home

    def overlay(self, env: Mapping[str, str], *, sessions: bool) -> CodexOverlay:
        root = self.generated or cache_dir("any-agent", env=env, home=_user(env)) / "codex-homes"
        return CodexOverlay(self.launch(env), root, sessions=sessions)


def _user(env: Mapping[str, str]) -> Path | None:
    return Path(env["HOME"]) if env.get("HOME") else None
