from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from any_budget import Budget, Cause, Ceiling, Grant, Rates, Row

D = Decimal


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        self.now += 1
        return self.now


def make(turn: str | None = "0.50", run: str | None = "1.00") -> Budget:
    return Budget(Ceiling(turn=None if turn is None else D(turn), run=None if run is None else D(run)), FakeClock())


def test_turn_within_both_ceilings_goes_on() -> None:
    budget = make()
    verdict = budget.record("r1", D("0.30"))
    assert not verdict.stop
    assert verdict.cause is None
    assert (verdict.turn, verdict.turn_spend, verdict.run_spend) == (1, D("0.30"), D("0.30"))


def test_expensive_turn_stops_with_turn_ceiling_and_is_still_recorded() -> None:
    budget = make()
    verdict = budget.record("r1", D("0.60"))
    assert verdict.cause is Cause.TURN_CEILING
    assert budget.spent("r1") == D("0.60")


def test_run_total_passing_ceiling_stops() -> None:
    budget = make()
    budget.record("r1", D("0.40"))
    budget.record("r1", D("0.40"))
    assert budget.record("r1", D("0.40")).cause is Cause.RUN_CEILING


def test_admit_refuses_once_run_ceiling_is_reached() -> None:
    budget = make()
    assert not budget.admit("r1").stop
    budget.record("r1", D("0.50"))
    budget.record("r1", D("0.50"))
    assert budget.admit("r1").cause is Cause.RUN_CEILING


def test_runs_do_not_share_spend() -> None:
    budget = make()
    budget.record("r1", D("0.90"))
    assert not budget.admit("r2").stop
    assert budget.spent("r2") == D(0)


def test_unknown_cost_is_not_zero_and_cannot_be_judged() -> None:
    budget = make()
    verdict = budget.record("r1", None)
    assert verdict.cause is Cause.UNPRICED
    assert verdict.turn_spend is None
    assert budget.spent("r1") == D(0)
    assert budget.admit("r1").cause is Cause.UNPRICED
    assert not budget.admit("r2").stop


def test_a_zero_cost_turn_is_a_real_row() -> None:
    budget = make()
    assert not budget.record("r1", D(0)).stop
    assert [r.amount for r in budget.rows] == [D(0)]


def test_rows_round_trip_through_json_and_rebuild_the_ledger() -> None:
    budget = make()
    budget.record("r1", D("0.25"))
    budget.record("r1", None)
    stored = [row.to_json() for row in budget.rows]
    rebuilt = Budget(Ceiling(run=D(1)), FakeClock(), [Row.from_json(d) for d in stored])
    assert rebuilt.rows == budget.rows
    assert rebuilt.rows[0].at == 1001.0
    assert rebuilt.admit("r1").cause is Cause.UNPRICED
    assert rebuilt.record("r2", D("0.1")).turn == 1


def test_a_malformed_row_is_refused() -> None:
    with pytest.raises(TypeError, match="not a spend row"):
        Row.from_json({"run_id": "r", "turn": "x", "amount": "1", "at": 1.0})


@pytest.mark.parametrize("amount", [D("-0.01"), D("NaN"), D("Infinity")])
def test_a_negative_or_non_finite_cost_is_refused(amount: Decimal) -> None:
    with pytest.raises(ValueError, match="cost"):
        make().record("r1", amount)


@pytest.mark.parametrize("kwargs", [{}, {"turn": D(0)}, {"run": D(-1)}, {"run": D("NaN")}])
def test_a_ceiling_needs_a_positive_amount(kwargs: dict[str, Decimal]) -> None:
    with pytest.raises(ValueError, match=r"ceiling|must be"):
        Ceiling(**kwargs)


def test_only_a_run_ceiling_ignores_turn_size() -> None:
    assert not make(turn=None).record("r1", D("0.99")).stop


def test_rates_price_cached_tokens_at_the_cached_rate() -> None:
    rates = Rates(input=D(3), output=D(15), cached=D("0.3"))
    assert rates.price(input=1_000_000, output=100_000, cached=500_000) == D("1.5") + D("0.15") + D("1.5")


def test_rates_without_a_cached_rate_bill_cached_tokens_as_input() -> None:
    assert Rates(input=D(2), output=D(10)).price(input=1_000_000, output=0, cached=400_000) == D(2)


def test_unknown_cached_is_billed_in_full_and_unknown_totals_have_no_price() -> None:
    rates = Rates(input=D(3), output=D(15), cached=D("0.3"))
    assert rates.price(input=1_000_000, output=0) == D(3)
    assert rates.price(input=None, output=10) is None
    assert rates.price(input=10, output=None) is None


def test_cached_above_input_is_refused() -> None:
    with pytest.raises(ValueError, match="cached cannot exceed"):
        Rates(input=D(1), output=D(1)).price(input=5, output=0, cached=6)


@given(st.lists(st.decimals(min_value=0, max_value=D("0.4"), places=2), max_size=12))
def test_spent_is_the_sum_and_the_verdict_agrees_with_the_ceiling(amounts: list[Decimal]) -> None:
    budget = make(turn=None, run="1.00")
    for amount in amounts:
        verdict = budget.record("r", amount)
        assert (verdict.cause is Cause.RUN_CEILING) == (budget.spent("r") > D(1))
    assert budget.spent("r") == sum(amounts, D(0))


def test_reserving_twice_against_one_ceiling_grants_seventy_then_thirty_cents() -> None:
    budget = make(turn=None, run="1.00")
    first = budget.reserve("r1", "h1", cap=D("0.70"))
    second = budget.reserve("r1", "h2", cap=D("0.70"))
    third = budget.reserve("r1", "h3", cap=D("0.70"))
    assert (first.amount, second.amount, third.amount) == (D("0.70"), D("0.30"), D(0))
    assert (first.cause, second.cause, third.cause) == (None, None, Cause.RUN_CEILING)
    assert third.stop


def test_a_grant_counts_spent_and_open_holds_and_the_turn_ceiling_caps_it() -> None:
    budget = make(turn="0.50", run="1.00")
    budget.record("r1", D("0.20"))
    assert budget.reserve("r1", "h1").amount == D("0.50")
    assert budget.reserve("r1", "h2", cap=D("0.90")).amount == D("0.30")


def test_reserve_is_idempotent_per_hold_id() -> None:
    budget = make(turn=None, run="1.00")
    assert budget.reserve("r1", "h", cap=D("0.60")) == budget.reserve("r1", "h", cap=D("0.60"))
    assert budget.held("r1") == D("0.60")


def test_settle_twice_is_a_no_op() -> None:
    budget = make(turn=None, run="1.00")
    budget.reserve("r1", "h", cap=D("0.70"))
    first = budget.settle("h", D("0.50"))
    assert budget.settle("h", D("0.10")) == first
    assert budget.spent("r1") == D("0.50")
    assert len(budget.rows) == 1


def test_settle_releases_the_unused_part_of_the_hold() -> None:
    budget = make(turn=None, run="1.00")
    budget.reserve("r1", "h", cap=D("0.70"))
    assert budget.reserve("r1", "x", cap=D("0.70")).amount == D("0.30")
    budget.settle("h", D("0.20"))
    assert budget.held("r1") == D("0.30")
    assert budget.reserve("r1", "y", cap=D("0.70")).amount == D("0.50")


def test_settling_an_unknown_hold_is_refused() -> None:
    with pytest.raises(KeyError):
        make().settle("nope", D(0))


def test_unknown_spend_blocks_a_reserve_and_an_unknown_settle_makes_it() -> None:
    budget = make()
    budget.record("r1", None)
    grant = budget.reserve("r1", "h", cap=D("0.10"))
    assert (grant.amount, grant.cause) == (D(0), Cause.UNPRICED)
    budget.reserve("r2", "h2", cap=D("0.10"))
    assert budget.settle("h2", None).cause is Cause.UNPRICED
    assert budget.reserve("r2", "h3", cap=D("0.10")).cause is Cause.UNPRICED


def test_a_refused_grant_holds_nothing_and_settles_as_nothing() -> None:
    budget = make()
    budget.record("r1", None)
    budget.reserve("r1", "h", cap=D("0.10"))
    assert budget.held("r1") == D(0)


def test_a_reserve_needs_a_cap_from_somewhere() -> None:
    with pytest.raises(ValueError, match="cap"):
        make(turn=None).reserve("r1", "h")


def test_concurrent_reserves_never_exceed_the_ceiling() -> None:
    budget = make(turn=None, run="1.00")

    def reserve_one(i: int) -> Grant:
        return budget.reserve("r1", f"h{i}", cap=D("0.07"))

    with ThreadPoolExecutor(32) as pool:
        grants = list(pool.map(reserve_one, range(200)))
    assert sum((g.amount for g in grants), D(0)) == D("1.00")
    assert budget.held("r1") == D("1.00")
