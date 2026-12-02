"""The pure decisions: candidates, the tests a mutant needs, the greedy keep set, who a run credits."""

from __future__ import annotations

import pytest

from mutation_prune import Domains, credited, greedy_cover, select
from mutation_prune.selection import by_function, covering, func_of, norm

SRC = "src/pkg"
DOMAINS = Domains(
    domains={"orders": ("orders.py", "orders/*"), "billing": ("billing.py",)},
    skip=("tests/conftest.py",),
    scenarios=("tests/scenarios/",),
)


def lines(file: str, *numbers: int) -> set[tuple[str, int]]:
    return {(f"{SRC}/{file}", n) for n in numbers}


def test_candidate_is_an_owned_unit_test_whose_lines_others_also_cover() -> None:
    by = {
        "tests/test_a.py::test_one": lines("orders.py", 1, 2),
        "tests/test_a.py::test_twin": lines("orders.py", 1, 2),
        "tests/test_a.py::test_sole": lines("orders.py", 1, 2, 9),  # line 9 is its alone: kept, never a candidate
        "tests/scenarios/test_s.py::test_flow": lines("orders.py", 1),
        "tests/test_b.py::test_billing": lines("billing.py", 5),
    }
    passed = dict.fromkeys(by, 0.1)
    got = select(DOMAINS, SRC, "orders", by, passed)
    assert got.candidates == ["tests/test_a.py::test_one", "tests/test_a.py::test_twin"]
    assert got.kept == ["tests/scenarios/test_s.py::test_flow", "tests/test_a.py::test_sole"]
    assert got.stats["owned_with_unique_lines"] == 1


def test_failed_and_skipped_tests_are_never_candidates() -> None:
    by = {
        "tests/test_a.py::test_one": lines("orders.py", 1),
        "tests/test_a.py::test_red": lines("orders.py", 1),
        "tests/conftest.py::test_helper": lines("orders.py", 1),
    }
    passed = {"tests/test_a.py::test_one": 0.1, "tests/conftest.py::test_helper": 0.1}
    got = select(DOMAINS, SRC, "orders", by, passed)
    assert got.candidates == ["tests/test_a.py::test_one"]
    assert got.stats["owned_skipped_or_failed"] == 2


def test_the_domain_is_found_through_the_source_parameter() -> None:
    by = {"tests/test_a.py::test_x": {("lib/pkg/orders.py", 1)}}
    other = Domains(domains={"orders": ("orders.py",)})
    assert select(other, "lib/pkg", "orders", by, {"tests/test_a.py::test_x": 0.1}).stats["owned"] == 1
    assert select(other, SRC, "orders", by, {"tests/test_a.py::test_x": 0.1}).stats["owned"] == 0


def test_unknown_domain_is_refused_before_work() -> None:
    with pytest.raises(KeyError, match="known: orders, billing"):
        select(DOMAINS, SRC, "nope", {}, {})


def test_covering_keeps_only_tests_reaching_a_mutants_lines() -> None:
    by = {"t1": lines("orders.py", 3), "t2": lines("orders.py", 4), "t3": lines("billing.py", 3)}
    assert covering(["t3", "t2", "t1"], by, f"{SRC}/orders.py", [3, 5]) == ["t1"]
    assert covering(["t1"], by, f"{SRC}/orders.py", []) == []


def test_greedy_cover_picks_the_test_killing_most_then_the_smallest_name() -> None:
    killers = {"m1": {"a", "b"}, "m2": {"b", "c"}, "m3": {"c"}, "m4": set()}
    assert greedy_cover(killers) == {"b": ["m1", "m2"], "c": ["m3"]}


@pytest.mark.parametrize(
    ("status", "failed", "ran", "expected"),
    [
        ("killed", ["t1", "other"], ["t1", "t2"], {"t1"}),
        ("killed", [], ["t1", "t2"], {"t1", "t2"}),
        ("timeout", [], ["t1", "t2"], {"t1", "t2"}),
        ("error", ["exit 2"], ["t1"], {"t1"}),
        ("survived", [], ["t1"], set()),
        ("no tests", [], [], set()),
    ],
)
def test_credit_goes_to_the_failing_tests_or_to_every_test_that_ran(
    status: str, failed: list[str], ran: list[str], expected: set[str]
) -> None:
    assert credited(status, failed, ran) == expected


def test_node_ids_lose_xdist_groups_and_parameters() -> None:
    assert norm("tests/t.py::test_a[x]@grp") == "tests/t.py::test_a[x]"
    assert func_of("tests/t.py::test_a[x]") == "tests/t.py::test_a"


def test_survivors_group_by_function_in_numeric_order() -> None:
    got = by_function(["pkg.f__mutmut_10", "pkg.f__mutmut_2", "pkg.g__mutmut_1"])
    assert got == {"pkg.f": ["2", "10"], "pkg.g": ["1"]}
