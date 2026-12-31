from __future__ import annotations

from pathlib import Path

import pytest
from gate_runner import linux_memory
from hypothesis import given, settings
from hypothesis import strategies as st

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
    tmp_path: Path, parent_limit: str, child_limit: str, expected: int
) -> None:
    parent, child = tmp_path / "parent", tmp_path / "parent" / "child"
    child.mkdir(parents=True)
    (parent / "memory.max").write_text(parent_limit)
    (child / "memory.max").write_text(child_limit)
    assert linux_memory.run_limit(physical=lambda: PHYSICAL_GIB * GIB, directories=lambda: [parent, child]) == expected


@settings(derandomize=True, max_examples=100)
@given(st.integers(min_value=0), st.lists(st.integers(min_value=0), max_size=10))
def test_run_limit_respects_physical_and_every_cgroup_capacity(physical: int, limits: list[int]) -> None:
    directories = [Path(str(index)) for index in range(len(limits))]
    budget = linux_memory.run_limit(
        physical=lambda: physical,
        directories=lambda: directories,
        reading=lambda path: str(limits[int(path.parent.name)]),
    )
    assert 0 <= budget <= physical // 2
    assert all(budget <= limit * 9 // 10 for limit in limits)
    assert budget == physical // 2 or any(budget == limit * 9 // 10 for limit in limits)
