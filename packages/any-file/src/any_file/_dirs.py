from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path
from typing import TYPE_CHECKING

from any_file._errors import AnyFileError
from any_file._paths import resolve_within

if TYPE_CHECKING:
    from collections.abc import Callable

_REMOVERS = (os.unlink, os.rmdir)


class UnsafeEmptyError(AnyFileError):
    pass


class _Writable:
    def __init__(self) -> None:
        self.tried: set[str] = set()

    def __call__(self, function: Callable[..., object], path: str, error: BaseException) -> None:
        if not isinstance(error, PermissionError) or path in self.tried:
            raise error
        self.tried.add(path)
        target = Path(path).parent if function in _REMOVERS else Path(path)
        if not os.path.lexists(target):
            return
        found = target.lstat()
        if not stat.S_ISDIR(found.st_mode):
            raise error
        target.chmod(stat.S_IMODE(found.st_mode) | stat.S_IRWXU)
        if function in _REMOVERS:
            function(path)
        else:
            shutil.rmtree(path, onexc=self)


def _remove(path: Path, retry: _Writable) -> None:
    if stat.S_ISDIR(path.lstat().st_mode):
        shutil.rmtree(path, onexc=retry)
        return
    try:
        path.unlink()
    except PermissionError as error:
        retry(os.unlink, str(path), error)


def empty_dir(path: Path, *, within: Path) -> tuple[Path, ...]:
    if not shutil.rmtree.avoids_symlink_attacks:
        msg = "this platform's rmtree can be raced through a symlink"
        raise UnsafeEmptyError(msg, str(path))
    resolve_within(within, path)
    if not stat.S_ISDIR(path.lstat().st_mode):
        msg = f"not a plain directory: {str(path)!r}"
        raise UnsafeEmptyError(msg, str(path))
    retry = _Writable()
    stayed: list[Path] = []
    for entry in sorted(path.iterdir()):
        try:
            _remove(entry, retry)
        except OSError as error:
            if not isinstance(error, FileNotFoundError):
                stayed.append(entry)
    return tuple(stayed)


def ensure_private_dir(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchmod(descriptor, 0o700)
    finally:
        os.close(descriptor)
