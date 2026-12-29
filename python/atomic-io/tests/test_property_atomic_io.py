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
