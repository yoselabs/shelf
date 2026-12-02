"""A test's target is resolved through the test file's imports, not by call name."""

from __future__ import annotations

from typing import TYPE_CHECKING

from test_lineage import act_target, bodies_of_tests, rank

if TYPE_CHECKING:
    from pathlib import Path


def _targets(shop: Path) -> dict[str, str | None]:
    bodies = bodies_of_tests(shop, "tests", "src", ["shop"])
    ranked = rank(shop)
    fns = {r.key for r in ranked}
    return {t: act_target(b, fns) for t, b in bodies.items()}


def test_a_same_named_test_helper_is_not_the_act(shop: Path) -> None:
    t = _targets(shop)
    assert t["tests/test_orders.py::test_place_counts"] == "src/shop/orders.py::place"


def test_a_module_alias_call_resolves_to_its_module_function(shop: Path) -> None:
    assert _targets(shop)["tests/test_reports.py::test_summary"] == "src/shop/reports.py::make_summary"


def test_a_read_back_after_a_state_change_names_the_state_change(shop: Path) -> None:
    assert _targets(shop)["tests/test_orders.py::test_save_then_read_back"] == "src/shop/orders.py::Store.save"


def test_the_last_call_before_the_first_assert_in_evaluation_order_wins(shop: Path) -> None:
    assert _targets(shop)["tests/test_orders.py::test_place_twice"] == "src/shop/orders.py::place"
