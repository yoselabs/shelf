from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from any_land.bisect import first_failing


@settings(derandomize=True, max_examples=200)
@given(count=st.integers(min_value=1, max_value=500), data=st.data())
def test_first_failing_finds_the_first_break_in_a_monotone_chain(count: int, data: st.DataObject) -> None:
    first = data.draw(st.integers(min_value=0, max_value=count - 1))
    probes: list[int] = []

    def fails(index: int) -> bool:
        probes.append(index)
        return index >= first

    assert first_failing(count, fails) == first
    assert len(probes) <= count.bit_length()
    assert all(0 <= probe < count for probe in probes)
