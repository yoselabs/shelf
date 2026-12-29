from __future__ import annotations

import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["FD_ENV", "ID_ENV", "announce", "descriptor", "scrub"]

FD_ENV = "GATE_NOTICE_FD"
ID_ENV = "GATE_NOTICE_ID"
RUN_CACHE_ENV = "GATE_RUN_CACHE"


def announce(env: Mapping[str, str], fd: int) -> dict[str, str]:
    info = os.fstat(fd)
    return {**env, FD_ENV: str(fd), ID_ENV: f"{info.st_dev}:{info.st_ino}"}


def descriptor(env: Mapping[str, str]) -> int | None:
    number, token = env.get(FD_ENV, ""), env.get(ID_ENV, "")
    if not number.isdigit() or not token:
        return None
    try:
        info = os.fstat(int(number))
    except OSError:
        return None
    return int(number) if token == f"{info.st_dev}:{info.st_ino}" else None


def scrub(env: Mapping[str, str]) -> dict[str, str]:
    return {name: value for name, value in env.items() if name not in (FD_ENV, ID_ENV, RUN_CACHE_ENV)}
