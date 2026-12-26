from __future__ import annotations

import pytest
from any_llm import Completion, ProviderName
from any_llm.cost import (
    DEFAULT_COST_POLICY,
    CostViolation,
    assert_within_budget,
    with_cost_guard,
)


class _FakeProvider:
    default_model = ""

    def __init__(self, name: ProviderName) -> None:
        self.name = name
        self.called = False

    async def complete(self, **kwargs: object) -> Completion:
        self.called = True
        return Completion(text="OK", model=str(kwargs.get("model") or ""))

    def available(self) -> bool:
        return True


@pytest.mark.parametrize(
    ("provider", "model", "allowed"),
    [
        (ProviderName.CLAUDE_CODE_CLI, "claude-opus-4-8", True),
        (ProviderName.CODEX_CLI, "gpt-5", True),
        (ProviderName.CLAUDE_CODE_SDK, "claude-sonnet-4-6", True),
        (ProviderName.CLAUDE_CODE_SDK, "claude-opus-4-8", True),
        (ProviderName.ANTHROPIC_API, "claude-haiku-4-5-20251001", True),
        (ProviderName.ANTHROPIC_API, "claude-sonnet-4-6", False),
        (ProviderName.ANTHROPIC_API, "claude-opus-4-8", False),
        (ProviderName.OPENAI_COMPATIBLE, "gpt-4o-mini", True),
        (ProviderName.OPENAI_COMPATIBLE, "llama-3.1-8b-instruct", True),
        (ProviderName.OPENAI_COMPATIBLE, "gpt-4o", False),
        (ProviderName.OPENAI_COMPATIBLE, "gpt-4-turbo", False),
        ("anthropic-api", "claude-sonnet-4-6", False),
        ("claude-code-sdk", "claude-opus-4-8", True),
        ("mystery-provider", "some-cheap-model", False),
    ],
)
def test_default_policy_allow_deny(provider: ProviderName | str, model: str, allowed: bool) -> None:
    assert DEFAULT_COST_POLICY.permits(provider, model) is allowed
    if allowed:
        assert_within_budget(provider, model)
    else:
        with pytest.raises(CostViolation):
            assert_within_budget(provider, model)


async def test_guard_raises_before_calling_inner() -> None:
    inner = _FakeProvider(ProviderName.ANTHROPIC_API)
    guarded = with_cost_guard(inner)

    with pytest.raises(CostViolation):
        await guarded.complete(user="hi", model="claude-sonnet-4-6")

    assert inner.called is False, "denied pair must not reach the network call"


async def test_guard_delegates_on_allowed_pair() -> None:
    inner = _FakeProvider(ProviderName.CLAUDE_CODE_SDK)
    guarded = with_cost_guard(inner)

    result = await guarded.complete(user="hi", model="claude-sonnet-4-6")

    assert result.text == "OK"
    assert inner.called is True


async def test_guard_forwards_attributes_and_available() -> None:
    inner = _FakeProvider(ProviderName.ANTHROPIC_API)
    inner.default_model = "claude-haiku-4-5-20251001"
    guarded = with_cost_guard(inner)

    assert guarded.name == ProviderName.ANTHROPIC_API
    assert guarded.default_model == "claude-haiku-4-5-20251001"  # pyrefly: ignore[missing-attribute]
    assert guarded.available() is True

    result = await guarded.complete(user="hi")
    assert result.text == "OK"
    assert inner.called is True
