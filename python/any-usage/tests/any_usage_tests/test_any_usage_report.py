from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from any_usage import Line, Row, Spend, report, spent


def _row(attempt_id: str, at: float, state: str = "done", *, cost: str | None = None, held: str | None = None) -> Row:
    return Row(
        attempt_id,
        at,
        "team",
        "smart",
        state=state,
        cost_usd=None if cost is None else Decimal(cost),
        reserved_usd=None if held is None else Decimal(held),
    )


@pytest.mark.parametrize(
    ("rows", "since", "expected"),
    [
        pytest.param((), 0.0, Spend(Decimal(0), Decimal(0), 0), id="rest-047-0"),
        pytest.param(
            (_row("a", 10, cost="1.25"), _row("b", 20, "failed", cost="0.75")), 0.0, Spend(Decimal("2.00"), Decimal(0), 0), id="rest-047-1"
        ),
        pytest.param(
            (_row("a", 99.9, cost="1"), _row("b", 100, cost="2"), _row("c", 101, cost="4")),
            100.0,
            Spend(Decimal(6), Decimal(0), 0),
            id="rest-047-2",
        ),
        pytest.param((_row("a", 10, "reserved", held="3"),), 100.0, Spend(Decimal(0), Decimal(3), 0), id="rest-047-3"),
        pytest.param((_row("a", 10, "reserved"),), 0.0, Spend(Decimal(0), Decimal(0), 0), id="rest-047-4"),
        pytest.param((_row("a", 10, "done", held="3"),), 0.0, Spend(Decimal(0), Decimal(3), 1), id="rest-047-5"),
        pytest.param((_row("a", 10, "unknown", cost="1", held="3"),), 0.0, Spend(Decimal(0), Decimal(3), 1), id="rest-047-6"),
        pytest.param((_row("a", 10, "failed"),), 100.0, Spend(Decimal(0), Decimal(0), 1), id="rest-047-7"),
        pytest.param((_row("a", 10, cost="1", held="3"),), 0.0, Spend(Decimal(1), Decimal(0), 0), id="rest-047-8"),
        pytest.param(
            (replace(_row("a", 10, cost="5"), license="other"), replace(_row("b", 10, "reserved", held="5"), license="other")),
            0.0,
            Spend(Decimal(0), Decimal(0), 0),
            id="rest-047-10",
        ),
    ],
)
def test_spent_keeps_settled_reserved_and_unknown_apart(rows: tuple[Row, ...], since: float, expected: Spend) -> None:
    assert spent(rows, "team", since) == expected


def test_total_is_settled_plus_reserved() -> None:
    assert Spend(Decimal("1.5"), Decimal("2.5"), 1).total == Decimal(4)


def test_report_groups_by_license_and_model_and_sorts() -> None:
    rows = (
        Row("a", 10, "team", "smart", state="done", input=100, cached=40, output=10, requests=2, seconds=1.5, cost_usd=Decimal("0.10")),
        Row("b", 30, "team", "smart", state="failed", input=50, cached=0, output=5, requests=1, seconds=0.5, cost_usd=Decimal("0.05")),
        Row(
            "c",
            20,
            "team",
            "smart",
            state="done",
            disposition="accepted",
            on_credits=True,
            input=1,
            cached=1,
            output=1,
            requests=1,
            seconds=1,
            cost_usd=Decimal(0),
        ),
        Row("d", 5, "solo", "quick"),
        Row("e", 6, "team", "quick", state="done", disposition="rejected", input=7),
    )
    assert report(rows) == (
        Line("solo", "quick", 1, 0, 0, 0, None, None, None, None, None, None, 5),
        Line("team", "quick", 1, 1, 0, 0, 7, None, None, None, None, None, 6),
        Line("team", "smart", 3, 2, 1, 1, 151, 41, 16, 4, 3.0, Decimal("0.15"), 30),
    )


@pytest.mark.parametrize("missing", ["input", "cached", "output", "requests", "seconds", "cost_usd"])
def test_a_sum_is_unknown_when_any_launch_leaves_the_count_out(missing: str) -> None:
    counts = {"input": 1, "cached": 1, "output": 1, "requests": 1}
    whole = Row("a", 1, "team", "smart", state="done", seconds=1.0, cost_usd=Decimal(1), **counts)
    partial = Row.from_json({key: value for key, value in whole.to_json().items() if key != missing} | {"attempt_id": "b"})
    (line,) = report((whole, partial))
    sums = {
        "input": line.input,
        "cached": line.cached,
        "output": line.output,
        "requests": line.requests,
        "seconds": line.seconds,
        "cost_usd": line.cost_usd,
    }
    assert sums.pop(missing) is None
    assert all(value == 2 for value in sums.values())


def test_no_rows_is_an_empty_report() -> None:
    assert report(()) == ()
