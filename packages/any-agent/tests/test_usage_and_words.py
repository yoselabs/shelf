import dataclasses
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from any_agent import ClaudeHarness, LaunchInputs, Summary, Usage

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
    assert u is not None
    assert u.requests == 3
    assert u.input is None
    assert not u.counted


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


def line(**kw: object) -> str:
    return json.dumps(kw)


def result(**kw: object) -> str:
    return line(type="result", subtype="success", is_error=False, session_id="s1", num_turns=1, **kw)


def fed(*lines: str) -> Summary:
    h = ClaudeHarness(env={})
    for ln in lines:
        h.parse_line(ln)
    return h.summary(0, "", "", None, timed_out=False)


def test_the_first_result_record_is_the_one_used_and_the_count_is_reported() -> None:
    s = fed(
        result(result="first", total_cost_usd=0.1, usage={"input_tokens": 1, "output_tokens": 1}),
        result(result="second", total_cost_usd=0.9, usage={"input_tokens": 7, "output_tokens": 7}),
    )
    assert (s.text, s.cost, s.res["tokens"]) == ("first", 0.1, {"in": 1, "cached": 0, "out": 1})
    assert s.res["result_records"] == 2


def test_one_result_record_is_counted_once_and_none_is_counted_zero() -> None:
    assert fed(result(result="x", usage={"input_tokens": 1, "output_tokens": 1})).res["result_records"] == 1
    assert fed(line(type="system", subtype="init")).res["result_records"] == 0


def test_unparsable_lines_are_counted_and_blank_or_non_object_lines_are_not_failures() -> None:
    s = fed('{"type": "result", "res', "", "   ", "[1, 2]", "not json at all", result(result="ok", usage={"input_tokens": 1}))
    assert s.res["unparsed_lines"] == 2
    assert s.text == "ok"


def test_a_clean_stream_reports_no_unparsed_lines() -> None:
    assert fed(result(result="ok")).res["unparsed_lines"] == 0


def test_a_resumed_claude_call_reports_its_own_call_and_no_cumulative_total() -> None:
    h = ClaudeHarness(env={})
    h.parse_line(line(type="system", subtype="init", session_id="s1", claude_code_version="2.1.0"))
    h.parse_line(result(result="after resume", total_cost_usd=0.02, usage={"input_tokens": 3, "output_tokens": 4}))
    s = h.summary(0, "", "", None, timed_out=False)
    usage = s.usage()
    assert usage is not None
    assert (usage.input, usage.output, usage.cumulative) == (3, 4, None)
    assert s.cost == pytest.approx(0.02)


def test_a_cost_only_result_is_an_answer_whose_usage_is_incomplete() -> None:
    s = fed(result(result="ok", total_cost_usd=0.1))
    assert s.res["answered"] is True
    assert s.res["tokens"] is None
    assert s.res["usage_incomplete"] is True


def test_a_result_with_counts_is_an_answer_with_complete_usage() -> None:
    s = fed(result(result="ok", total_cost_usd=0.1, usage={"input_tokens": 1, "output_tokens": 1}))
    assert (s.res["answered"], s.res["usage_incomplete"]) == (True, False)


def test_a_run_with_no_result_record_is_not_answered_and_its_usage_is_incomplete() -> None:
    s = fed(line(type="assistant", message={"id": "m", "usage": {"input_tokens": 1, "output_tokens": 1}, "content": []}))
    assert (s.res["answered"], s.res["usage_incomplete"]) == (False, True)


def test_an_error_result_is_not_an_answer_even_with_complete_usage() -> None:
    s = fed(line(type="result", is_error=True, result="API Error: 500", usage={"input_tokens": 1, "output_tokens": 1}))
    assert (s.res["answered"], s.res["usage_incomplete"]) == (False, False)


def test_claude_2_1_143_resumed_call_pins_per_call_usage_one_result_and_a_clean_stream() -> None:
    h = ClaudeHarness(env={})
    for ln in (Path(__file__).parent / "golden" / "claude_2_1_143_resumed.jsonl").read_text().splitlines():
        h.parse_line(ln)
    s = h.summary(0, "", "", None, timed_out=False)
    assert s.harness_version == "2.1.143"
    assert (s.res["ref"], s.res["result_records"], s.res["unparsed_lines"], s.res["answered"], s.res["usage_incomplete"]) == (
        "s-resumed",
        1,
        0,
        True,
        False,
    )
    assert s.res["tokens"] == {"in": 904, "cached": 900, "out": 6}
    assert "cumulative" not in s.res
    assert s.cost == pytest.approx(0.03)
