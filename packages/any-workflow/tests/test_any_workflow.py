"""A workflow file loads strictly and compiles to a plan; a bad file names the key that is wrong."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st

from any_workflow import WorkflowError, compile_plan, load

if TYPE_CHECKING:
    import random

GOOD = """\
schema: factory.workflow/2
name: default
version: 1
defaults: {model: "tier:mid", budget_usd: 2.0, timeout_s: 1800, max_attempts: 2}
requires:
  tools: {opencodereview: "==1.2.0"}
nodes:
  - id: triage
    kind: agent
    prompt: prompts/triage.md
    out: triage.v1
  - id: implement
    kind: agent
    role: build
    depends_on: [triage]
    prompt: prompts/implement.md
  - id: checks
    kind: gate
    exec: shell
    argv: [just, check]
    depends_on: [implement]
    retry: {max: 3, goto: implement, feedback: capped}
  - id: reflect
    kind: agent
    final: true
    prompt: prompts/reflect.md
  - id: each_stage
    kind: tool
    exec: python
    call: repo_checks.migrations:verify
    depends_on: [triage]
    foreach: triage.stages
"""


def _with(old: str, new: str) -> str:
    assert old in GOOD
    return GOOD.replace(old, new)


def test_a_good_file_loads_and_compiles_in_dependency_order_with_final_last() -> None:
    plan = compile_plan(load(GOOD))
    assert [s.node.id for s in plan.steps] == ["triage", "implement", "checks", "each_stage", "reflect"]
    checks = plan.steps[2]
    assert (checks.back_to, checks.max_tries) == ("implement", 4)
    assert plan.steps[1].node.model == "tier:mid"  # an agent takes the default model
    assert "on failure back to implement" in plan.render()
    assert "for each triage.stages" in plan.render()


def test_the_digest_follows_the_text_and_pins_the_plan() -> None:
    first, second = load(GOOD), load(GOOD + "\n# a comment changes the digest\n")
    assert first.digest != second.digest
    assert compile_plan(first).digest == first.digest


@pytest.mark.parametrize(
    ("text", "where"),
    [
        (GOOD.replace("factory.workflow/2", "factory.workflow/1"), "schema"),
        (_with("name: default", "name: default\nsurprise: 1"), "file"),
        (_with("kind: gate", "kind: wizard"), "nodes.checks.kind"),
        (_with("exec: shell", "exec: prompt"), "nodes.checks.exec"),
        (_with("    argv: [just, check]\n", ""), "nodes.checks.argv"),
        (_with("call: repo_checks.migrations:verify", "call: nocolon"), "nodes.each_stage.call"),
        (_with("depends_on: [implement]", "depends_on: [nowhere]"), "nodes.checks.depends_on"),
        (_with("goto: implement", "goto: nowhere"), "nodes.checks.retry.goto"),
        (_with("max: 3", "max: 0"), "nodes.checks.retry.max"),
        (_with("foreach: triage.stages", "foreach: reflect.items"), "nodes.each_stage.foreach"),
        (_with('"==1.2.0"', '"1.2.0"'), "requires.tools.opencodereview"),
        (_with("    kind: gate\n", "    kind: gate\n    prompt: x\n"), "nodes.checks.prompt"),
    ],
)
def test_a_bad_file_names_the_key(text: str, where: str) -> None:
    with pytest.raises(WorkflowError) as caught:
        compile_plan(load(text))
    assert caught.value.where == where


def test_a_retry_may_only_go_back_to_an_ancestor() -> None:
    text = _with("goto: implement", "goto: each_stage")
    with pytest.raises(WorkflowError) as caught:
        compile_plan(load(text))
    assert caught.value.where == "nodes.checks.retry.goto"


def test_a_cycle_is_refused() -> None:
    text = _with("  - id: triage\n    kind: agent\n", "  - id: triage\n    kind: agent\n    depends_on: [implement]\n")
    with pytest.raises(WorkflowError, match="cycle"):
        compile_plan(load(text))


def test_ids_are_unique_and_yaml_must_parse() -> None:
    with pytest.raises(WorkflowError, match="more than once"):
        load(_with("id: reflect", "id: triage"))
    with pytest.raises(WorkflowError, match="not readable YAML"):
        load("a: [unclosed")


@given(st.integers(min_value=1, max_value=8), st.randoms(use_true_random=False))
def test_any_acyclic_declaration_order_compiles_with_every_node_after_its_dependencies(count: int, rng: random.Random) -> None:
    ids = [f"n{i}" for i in range(count)]
    deps = {n: sorted(rng.sample(ids[:i], rng.randint(0, i))) for i, n in enumerate(ids)}
    order = ids[:]
    rng.shuffle(order)  # declared out of dependency order
    nodes = "".join(
        f"  - id: {n}\n    kind: tool\n    exec: shell\n    argv: [x]\n    depends_on: {deps[n]}\n".replace("'", "") for n in order
    )
    plan = compile_plan(load(f"schema: factory.workflow/2\nname: p\nversion: 1\nnodes:\n{nodes}"))
    seen: list[str] = []
    for step in plan.steps:
        assert set(step.node.depends_on) <= set(seen)
        seen.append(step.node.id)
    assert sorted(seen) == sorted(ids)
