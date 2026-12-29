from __future__ import annotations

import datetime as dt

import pytest
from any_frontmatter import opt_str, str_seq, written_nothing


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(" padded ", " padded ", id="rest-066-1"),
        pytest.param(None, None, id="rest-066-2"),
        pytest.param(0, "0", id="rest-066-6"),
        pytest.param(dt.date(2026, 9, 12), "2026-09-12", id="rest-066-8"),
        pytest.param([1, 2], "[1, 2]", id="rest-066-9"),
    ],
)
def test_opt_str(value: object, expected: str | None) -> None:
    assert opt_str(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(("a", "b"), ("a", "b"), id="rest-099-1"),
        pytest.param(None, (), id="rest-099-3"),
        pytest.param(["a", "", None, "b"], ("a", "b"), id="rest-099-5"),
        pytest.param([1, 2], ("1", "2"), id="rest-099-6"),
    ],
)
def test_str_seq(value: object, expected: tuple[str, ...]) -> None:
    assert str_seq(value) == expected


def test_a_value_whose_str_raises_is_a_miss() -> None:
    class Hostile:
        def __str__(self) -> str:
            msg = "boom"
            raise RuntimeError(msg)

    assert opt_str(Hostile()) is None
    assert str_seq([Hostile(), "kept"]) == ("kept",)


@pytest.mark.parametrize(
    ("value", "empty"),
    [
        pytest.param(None, True, id="rest-098-0"),
        pytest.param("", True, id="rest-098-1"),
        pytest.param([], True, id="rest-098-2"),
        pytest.param({}, True, id="rest-098-3"),
        pytest.param(0, False, id="rest-098-4"),
        pytest.param(" ", False, id="rest-098-7"),
    ],
)
def test_written_nothing_is_the_four_empties(value: object, empty: bool) -> None:
    assert written_nothing(value) is empty
