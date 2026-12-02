"""`rank` orders functions by tests aimed at them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from test_lineage import rank

if TYPE_CHECKING:
    from pathlib import Path


def test_most_aimed_first_with_their_tests(shop: Path) -> None:
    top = rank(shop)[0]
    assert (top.key, top.aimed) == ("src/shop/orders.py::place", 2)
    assert top.tests == [
        "tests/test_orders.py::test_place_counts",
        "tests/test_orders.py::test_place_twice",
    ]


def test_unaimed_functions_are_listed_last_with_zero(shop: Path) -> None:
    last = rank(shop)[-1]
    assert last.aimed == 0
    assert last.key == "src/shop/orders.py::Store.get"
