from __future__ import annotations

import tempfile
from pathlib import Path

from atomic_io import atomic_write_text
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

_IO_SETTINGS = settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])

_CONTENT = st.text(max_size=2000)


@given(text=_CONTENT)
@_IO_SETTINGS
def test_property_write_then_read_round_trips(text: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "note.txt"
        atomic_write_text(target, text)
        assert target.read_bytes() == text.encode("utf-8")


@given(first=_CONTENT, second=_CONTENT)
@_IO_SETTINGS
def test_property_second_write_fully_replaces_first(first: str, second: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "note.txt"
        atomic_write_text(target, first)
        atomic_write_text(target, second)
        assert target.read_bytes() == second.encode("utf-8")


@given(text=_CONTENT)
@_IO_SETTINGS
def test_property_no_temp_file_left_behind_on_success(text: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        target = tmp_path / "note.txt"
        atomic_write_text(target, text)
        leftovers = [p for p in tmp_path.iterdir() if p != target]
        assert leftovers == []


@given(depth=st.integers(min_value=1, max_value=5), text=_CONTENT)
@_IO_SETTINGS
def test_property_creates_parent_dirs_of_any_depth(depth: int, text: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp)
        for i in range(depth):
            target = target / f"level{i}"
        target = target / "note.txt"
        atomic_write_text(target, text)
        assert target.read_bytes() == text.encode("utf-8")
