from __future__ import annotations

from gate_runner.cli_test import PlanError, parse_plan
from hypothesis import given, settings
from hypothesis import strategies as st


@settings(derandomize=True, max_examples=100)
@given(st.text())
def test_parse_plan_accepts_arbitrary_text_or_reports_a_plan_error(text: str) -> None:
    try:
        parsed = parse_plan(text)
    except PlanError as error:
        message = str(error)
    else:
        assert parse_plan("\n".join(f"{path}\t{key}" for path, key in parsed)) == parsed
        return
    assert "fields, want path or path<TAB>key" in message


@settings(derandomize=True, max_examples=50)
@given(st.lists(st.tuples(st.text(alphabet="abc /._-", min_size=1).filter(str.strip), st.text(alphabet="0123456789abcdef"))))
def test_parse_plan_round_trips_suite_paths_and_receipt_keys(plan: list[tuple[str, str]]) -> None:
    assert parse_plan("\n".join(f"{path}\t{key}" for path, key in plan)) == plan
