from __future__ import annotations

import re

from hypothesis import example, given, settings
from hypothesis import strategies as st
from timefmt import fmt_dur

_TIER_PATTERN = re.compile(
    r"^(?P<ms>\d+)ms$"
    r"|^(?P<s1>\d+\.\d)s$"
    r"|^(?P<s2>\d+)s$"
    r"|^(?P<m>\d+)m(?P<s3>\d{2})s$"
)


@given(ms=st.integers(min_value=0, max_value=10_000_000))
@settings(max_examples=300)
def test_property_output_always_matches_exactly_one_tier_shape(ms: int) -> None:
    out = fmt_dur(ms)
    match = _TIER_PATTERN.match(out)
    assert match is not None, f"fmt_dur({ms}) = {out!r} matches none of the four documented shapes"


@given(ms=st.integers(min_value=0, max_value=10_000_000))
@example(ms=1450)
@settings(max_examples=300)
def test_property_embedded_number_approximates_ms_independently(ms: int) -> None:
    out = fmt_dur(ms)
    match = _TIER_PATTERN.match(out)
    assert match is not None
    if match.group("ms") is not None:
        assert int(match.group("ms")) == ms
    elif match.group("s1") is not None:
        assert abs(float(match.group("s1")) - ms / 1000) <= 0.05 + 1e-9
    elif match.group("s2") is not None:
        shown = int(match.group("s2"))
        assert shown * 1000 <= ms < (shown + 1) * 1000
    else:
        minutes, secs = int(match.group("m")), int(match.group("s3"))
        assert minutes * 60 + secs == ms // 1000


@given(ms=st.integers(min_value=-10_000_000, max_value=-1))
@settings(max_examples=100)
def test_property_negative_duration_does_not_crash(ms: int) -> None:
    fmt_dur(ms)
