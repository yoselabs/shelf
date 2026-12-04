"""Summary.usage() reads `res` once (unknown is not zero); LaunchInputs refuses a model, effort or resume that is not one word."""

import dataclasses
from collections.abc import Callable

import pytest

from any_agent import LaunchInputs, Summary, Usage

replace_inputs: Callable[..., LaunchInputs] = dataclasses.replace
BASE = LaunchInputs(exe="x", cwd="/w", model="m", effort="high", prompt="p", env={})


def test_usage_reports_what_the_harness_said_and_nothing_more() -> None:
    s = Summary(
        res={
            "tokens": {"in": 10, "cached": 4, "out": 3},
            "cumulative": {"in": 30, "out": 9, "reasoning": 2},
            "requests": 2,
            "usage_incomplete": False,
        }
    )
    assert s.usage() == Usage(input=10, cached=4, output=3, requests=2, incomplete=False, cumulative=Usage(input=30, output=9, reasoning=2))


@pytest.mark.parametrize("res", [{}, {"tokens": {}}, {"tokens": {"in": None, "out": -1}}, {"tokens": "x"}, {"requests": True}])
def test_no_usage_is_none_not_zero(res: dict[str, object]) -> None:
    assert Summary(res=res).usage() is None  # type: ignore[arg-type]


def test_a_request_count_alone_is_usage_with_unknown_tokens() -> None:
    u = Summary(res={"requests": 3}).usage()
    assert u is not None and u.requests == 3 and u.input is None and not u.counted


@pytest.mark.parametrize("field", ["model", "effort", "resume"])
@pytest.mark.parametrize("bad", ["-x", "two words", "tab\there", "line\nbreak", "bell\x07"])
def test_a_word_field_refuses_a_flag_or_free_text(field: str, bad: str) -> None:
    with pytest.raises(ValueError, match=field):
        replace_inputs(BASE, **{field: bad})


def test_empty_model_and_effort_mean_the_default_but_an_empty_resume_is_refused() -> None:
    assert replace_inputs(BASE, model="", effort="").model == ""
    assert replace_inputs(BASE, resume=None).resume is None
    with pytest.raises(ValueError, match="resume"):
        replace_inputs(BASE, resume="")
    assert replace_inputs(BASE, model="moonshotai/kimi-k2", resume="0199-abc").resume == "0199-abc"
