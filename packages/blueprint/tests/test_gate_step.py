from __future__ import annotations

import pytest
from blueprint.gate_step import Env, Limits, Step


def test_a_step_with_no_body_is_defined_elsewhere_and_renders_nothing() -> None:
    assert Step("lint-changed").recipe() == ""


def test_a_need_that_is_not_a_recipe_name_is_dropped() -> None:
    assert Step("a", run=("c",), needs=("ok-1", "mod::step", "x; rm -rf /")).recipe().splitlines() == [
        "[group('gate')]",
        "a: ok-1 mod::step",
        "    c",
    ]


def test_a_memory_limit_wraps_the_one_line_command_in_the_cap_wrapper() -> None:
    step = Step("big", run=("run s.py --x 'y'",), limits=Limits(max_rss_mb=2048))
    assert (
        step.recipe(capper="engine capped").splitlines()[-1]
        == "    engine capped --max-rss-mb 2048 -- sh -c 'run s.py --x '\"'\"'y'\"'\"''"
    )


def test_a_limit_on_a_many_line_body_is_refused_because_the_wrapper_takes_one_command() -> None:
    with pytest.raises(ValueError, match="one command line"):
        Step("big", run=("a", "b"), limits=Limits(max_rss_mb=10)).recipe(capper="engine capped")
    with pytest.raises(ValueError, match="one command line"):
        Step("big", run=("a",), limits=Limits(max_rss_mb=10)).recipe()


def test_a_stack_step_runs_in_the_stack_folder_and_an_engine_step_does_not() -> None:
    assert Step("s", run=("c",), env=Env.STACK).recipe().splitlines()[0] == "[working-directory('@PY@')]"
    assert "working-directory" not in Step("e", run=("c",), env=Env.ENGINE).recipe()
