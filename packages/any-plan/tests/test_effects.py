"""The effect constructors: a process has a timeout, always."""

from __future__ import annotations

import math

import pytest

from any_plan import Acquire, Run


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_a_process_timeout_must_be_positive_and_finite(bad: float) -> None:
    with pytest.raises(ValueError, match="timeout"):
        Run(("true",), bad)


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_a_lock_timeout_must_be_positive_and_finite(bad: float) -> None:
    with pytest.raises(ValueError, match="timeout"):
        Acquire(__import__("pathlib").Path("l"), bad)
