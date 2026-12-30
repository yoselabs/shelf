from __future__ import annotations

from pathlib import Path

import pytest
from gate_runner import linux_memory

GIB = 1024**3
PHYSICAL_GIB = 28


@pytest.mark.parametrize(("limit", "expected"), [("max", 14), (str(8 * GIB), 4), (str(64 * GIB), 14)])
def test_limit_is_half_the_smaller_physical_or_cgroup_capacity(monkeypatch: pytest.MonkeyPatch, limit: str, expected: int) -> None:
    monkeypatch.setattr(linux_memory.os, "sysconf_names", {"SC_PHYS_PAGES": 1})
    monkeypatch.setattr(linux_memory.os, "sysconf", lambda name: {"SC_PHYS_PAGES": PHYSICAL_GIB * GIB, "SC_PAGE_SIZE": 1}[name])
    monkeypatch.setattr(linux_memory, "_cgroup_directories", lambda: [Path("/fake/parent"), Path("/fake/parent/child")])
    monkeypatch.setattr(linux_memory, "_read_memory_file", lambda path: limit if path.parent.name == "parent" else "max")
    assert linux_memory.run_limit() == expected * GIB
