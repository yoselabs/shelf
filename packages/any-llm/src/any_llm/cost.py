from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatch
from typing import TYPE_CHECKING, Any

from any_llm.base import ProviderName
from any_llm.errors import AnyLLMError

if TYPE_CHECKING:
    from any_llm.base import Completion, LLMProvider, PromptParts


class CostViolation(AnyLLMError, RuntimeError):  # noqa: N818
    pass


@dataclass(frozen=True, slots=True)
class CostPolicy:
    allow: tuple[tuple[ProviderName, tuple[str, ...]], ...]

    def permits(self, provider: ProviderName | str, model: str) -> bool:
        m = (model or "").lower()
        return any(pid == provider and any(fnmatch(m, p) for p in patterns) for pid, patterns in self.allow)


DEFAULT_COST_POLICY = CostPolicy(
    allow=(
        (ProviderName.CLAUDE_CODE_CLI, ("*",)),
        (ProviderName.CODEX_CLI, ("*",)),
        (ProviderName.CLAUDE_CODE_SDK, ("*",)),
        (ProviderName.ANTHROPIC_API, ("*haiku*",)),
        (ProviderName.OPENAI_COMPATIBLE, ("*mini*", "*nano*", "*flash*", "*small*", "*7b*", "*8b*", "*haiku*")),
    )
)


def assert_within_budget(
    provider: ProviderName | str,
    model: str,
    policy: CostPolicy = DEFAULT_COST_POLICY,
) -> None:
    if not policy.permits(provider, model):
        msg = (
            f"provider={str(provider)!r} model={model!r} is not permitted by the cost "
            "policy — refusing to bill an expensive or metered model. Use a flat-cost "
            "subscription backend, or add the pair to the CostPolicy allowlist to opt in "
            "deliberately."
        )
        raise CostViolation(msg)


class _GuardedProvider:
    def __init__(self, inner: LLMProvider, policy: CostPolicy) -> None:
        self._inner = inner
        self._policy = policy
        self.name: ProviderName = inner.name

    async def complete(
        self,
        *,
        user: str,
        system: tuple[str, ...] | str = (),
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        thinking_disabled: bool = True,
        parts: PromptParts | None = None,
    ) -> Completion:
        effective = model or getattr(self._inner, "default_model", "") or ""
        assert_within_budget(self.name, effective, self._policy)
        return await self._inner.complete(
            user=user,
            system=system,
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            thinking_disabled=thinking_disabled,
            parts=parts,
        )

    def available(self) -> bool:
        return self._inner.available()

    def __getattr__(self, item: str) -> Any:  # pyrefly: ignore[explicit-any]
        inner = self.__dict__.get("_inner")
        if inner is None:
            raise AttributeError(item)
        return getattr(inner, item)


def with_cost_guard(provider: LLMProvider, policy: CostPolicy = DEFAULT_COST_POLICY) -> LLMProvider:
    return _GuardedProvider(provider, policy)


__all__ = [
    "DEFAULT_COST_POLICY",
    "CostPolicy",
    "CostViolation",
    "assert_within_budget",
    "with_cost_guard",
]
