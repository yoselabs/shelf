from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from stream_proc import capture

if TYPE_CHECKING:
    from collections.abc import Callable

MOUNTINFO_REQUIRED_FIELDS = 6
RUN_MEMORY_DIVISOR = 2
CGROUP_MEMORY_LIMIT_NUMERATOR = 9
CGROUP_MEMORY_LIMIT_DENOMINATOR = 10


def _read_memory_file(path: Path) -> str | OSError:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        return error


def _number(text: str | OSError) -> int | None:
    if isinstance(text, OSError):
        return None
    text = text.strip()
    return int(text) if text.isdecimal() else None


def _fields(text: str | OSError) -> dict[str, int]:
    fields: dict[str, int] = {}
    if isinstance(text, OSError):
        return fields
    for line in text.splitlines():
        parts = line.split()
        if len(parts) > 1 and (value := _number(parts[1])) is not None:
            fields[parts[0].removesuffix(":")] = value
    return fields


def _unescape(path: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), path)


def _cgroup_directories() -> list[Path]:
    cgroup = _read_memory_file(Path("/proc/self/cgroup"))
    mounts = _read_memory_file(Path("/proc/self/mountinfo"))
    if isinstance(cgroup, OSError) or isinstance(mounts, OSError):
        return []
    membership = next((line[3:] for line in cgroup.splitlines() if line.startswith("0::")), None)
    if membership is None:
        return []
    group = PurePosixPath(membership)
    if not group.is_absolute() or ".." in group.parts:
        return []
    directories: list[Path] = []
    for line in mounts.splitlines():
        before, separator, after = line.partition(" - ")
        fields = before.split()
        if not separator or not after.startswith("cgroup2 ") or len(fields) < MOUNTINFO_REQUIRED_FIELDS:
            continue
        root = PurePosixPath(_unescape(fields[3]))
        if not group.is_relative_to(root):
            continue
        mount = Path(_unescape(fields[4]))
        directory = mount / group.relative_to(root)
        while True:
            directories.append(directory)
            if directory == mount:
                break
            directory = directory.parent
    return directories


def available_bytes(fallback: int) -> int:
    available = _fields(_read_memory_file(Path("/proc/meminfo"))).get("MemAvailable")
    budget = fallback if available is None else available * 1024
    for directory in _cgroup_directories():
        limit = _number(_read_memory_file(directory / "memory.max"))
        current = _number(_read_memory_file(directory / "memory.current"))
        if limit is None or current is None:
            continue
        reclaimable = _fields(_read_memory_file(directory / "memory.stat")).get("inactive_file", 0)
        headroom = max(0, limit - max(0, current - reclaimable))
        budget = min(budget, headroom)
    return budget


def physical_bytes() -> int:
    if "SC_PHYS_PAGES" in os.sysconf_names:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    return int(capture(["sysctl", "-n", "hw.memsize"], timeout=10.0).text.strip())


def run_limit(
    *,
    physical: Callable[[], int] = physical_bytes,
    directories: Callable[[], list[Path]] = _cgroup_directories,
    reading: Callable[[Path], str | OSError] = _read_memory_file,
) -> int:
    budget = physical() // RUN_MEMORY_DIVISOR
    for directory in directories():
        limit = _number(reading(directory / "memory.max"))
        if limit is not None:
            budget = min(budget, limit * CGROUP_MEMORY_LIMIT_NUMERATOR // CGROUP_MEMORY_LIMIT_DENOMINATOR)
    return budget
