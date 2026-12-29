from __future__ import annotations

import math

import pytest

from any_plan import Acquire, Run


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(0.0, id="rest-277-0"),
        pytest.param(math.nan, id="rest-277-2"),
    ],
)
def test_a_process_timeout_must_be_positive_and_finite(bad: float) -> None:
    with pytest.raises(ValueError, match="timeout"):
        Run(("true",), bad)


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(0.0, id="rest-278-0"),
        pytest.param(math.nan, id="rest-278-2"),
    ],
)
def test_a_lock_timeout_must_be_positive_and_finite(bad: float) -> None:
    with pytest.raises(ValueError, match="timeout"):
        Acquire(__import__("pathlib").Path("l"), bad)
