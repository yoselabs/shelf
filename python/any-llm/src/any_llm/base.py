from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal, Protocol, cast, runtime_checkable

from any_llm.errors import AnyLLMError

if TYPE_CHECKING:
    from collections.abc import Mapping

Effort = Literal["low", "medium", "high"]


class ProviderName(StrEnum):
    CLAUDE_CODE_CLI = "claude-code-cli"
    CODEX_CLI = "codex-cli"
    CLAUDE_CODE_SDK = "claude-code-sdk"
    ANTHROPIC_API = "anthropic-api"
    OPENAI_COMPATIBLE = "openai-compatible"


@dataclass(frozen=True, slots=True)
class PromptParts:
    system: str
    cache_prefix: str
    tail: str


@dataclass(slots=True)
class Completion:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    raw: dict[str, object] | None = None


@runtime_checkable
class LLMProvider(Protocol):
    @property
    def name(self) -> ProviderName: ...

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
    ) -> Completion: ...

    def available(self) -> bool: ...


@runtime_checkable
class StructuredProvider(LLMProvider, Protocol):
    supports_structured: bool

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
        response_schema: Mapping[str, object] | None = None,
        effort: Effort | None = None,
    ) -> Completion: ...


def require_structured(provider: LLMProvider) -> StructuredProvider:
    if getattr(provider, "supports_structured", False) is not True:
        msg = f"{provider.name} cannot enforce a response schema or an effort"
        raise AnyLLMError(msg, retryable=False, hint="use provider codex-cli, or drop response_schema / effort")
    return cast("StructuredProvider", provider)


__all__ = ["Completion", "Effort", "LLMProvider", "PromptParts", "ProviderName", "StructuredProvider", "require_structured"]
