"""exact_keys, the rule a decoder names, the repair prompt, and the strict schema made from a pydantic model."""

import pytest
from pydantic import BaseModel

from any_agent import (
    InvalidAnswer,
    MissingAnswer,
    RuleBrokenError,
    decode_answer,
    exact_keys,
    repair_prompt,
    strict_problems,
    strict_schema,
)


def test_exact_keys_returns_the_values_in_order_or_refuses() -> None:
    assert exact_keys({"b": 2, "a": 1}, ("a", "b")) == (1, 2)
    for bad in ({"a": 1}, {"a": 1, "b": 2, "c": 3}, [1], None):
        with pytest.raises(ValueError, match="exactly these keys: a, b"):
            exact_keys(bad, ("a", "b"))


def test_a_decoder_that_names_its_rule_has_it_kept() -> None:
    def decode(value: object) -> str:
        rule, why = "paths", "paths must be unique"
        raise RuleBrokenError(rule, why)

    got = decode_answer('{"x": 1}', decode)
    assert got == InvalidAnswer(kind="schema", reason="paths must be unique", rule="paths")
    assert decode_answer('{"x": 1}', lambda v: exact_keys(v, ("y",))) == InvalidAnswer(  # a plain ValueError has no rule
        kind="schema", reason="answer must be an object with exactly these keys: y"
    )


def test_the_repair_prompt_says_the_rule_and_asks_the_same_session() -> None:
    text = repair_prompt(InvalidAnswer(kind="schema", reason="paths must be unique", rule="paths"))
    assert text.startswith("Your previous answer broke this rule: paths: paths must be unique\n") and "same session" in text
    assert "json: bad" in repair_prompt(InvalidAnswer(kind="json", reason="bad"))
    assert "it was empty" in repair_prompt(MissingAnswer())


class Inner(BaseModel):
    name: str
    tags: list[str] = []


class Plan(BaseModel):
    disposition: str
    message: str | None = None
    inner: Inner
    items: list[Inner]


def test_the_strict_schema_of_a_model_passes_its_own_checker() -> None:
    schema = strict_schema(Plan)
    assert strict_problems(schema) == []
    assert schema["additionalProperties"] is False and schema["required"] == ["disposition", "message", "inner", "items"]
    assert "title" not in schema and "$defs" not in schema
    assert schema["properties"]["inner"]["required"] == ["name", "tags"]  # type: ignore[index,call-overload]


def test_the_checker_names_every_way_a_schema_is_not_strict() -> None:
    bad = {"type": "object", "properties": {"a": {"type": "string", "default": ""}}, "required": [], "oneOf": []}
    problems = strict_problems(bad)
    assert any("oneOf is not allowed at the root" in p for p in problems)
    assert any("additionalProperties must be false" in p for p in problems)
    assert any("every property must be required" in p for p in problems)
    assert any("root.a: default is not an allowed keyword" in p for p in problems)
    assert strict_problems({"type": "string"}) == ["root: must be a plain object"]
