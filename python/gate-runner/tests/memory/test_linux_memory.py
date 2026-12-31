from __future__ import annotations

from pathlib import Path

import pytest
from gate_runner import linux_memory

GIB = 1024**3
PHYSICAL_GIB = 28


@pytest.mark.parametrize(
    ("parent_limit", "child_limit", "expected"),
    [
        ("max", "max", 14 * GIB),
        (str(8 * GIB), str(16 * GIB), 8 * GIB * 9 // 10),
        (str(16 * GIB), str(8 * GIB), 8 * GIB * 9 // 10),
        (str(64 * GIB), "max", 14 * GIB),
    ],
)
def test_limit_is_half_physical_or_nine_tenths_smallest_cgroup_capacity(
    monkeypatch: pytest.MonkeyPatch, parent_limit: str, child_limit: str, expected: int
) -> None:
    monkeypatch.setattr(linux_memory.os, "sysconf_names", {"SC_PHYS_PAGES": 1})
    monkeypatch.setattr(linux_memory.os, "sysconf", lambda name: {"SC_PHYS_PAGES": PHYSICAL_GIB * GIB, "SC_PAGE_SIZE": 1}[name])
    monkeypatch.setattr(linux_memory, "_cgroup_directories", lambda: [Path("/fake/parent"), Path("/fake/parent/child")])
    monkeypatch.setattr(linux_memory, "_read_memory_file", lambda path: parent_limit if path.parent.name == "parent" else child_limit)
    assert linux_memory.run_limit() == expected
