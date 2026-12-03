"""any-llm — stop caring which LLM provider is underneath.

One async, structured completion contract (:class:`LLMProvider`) returning a rich
:class:`Completion` (text + token/cost/latency accounting), with five shipped
backends behind one interface:

- ``claude-code-cli`` — subscription-billed ``claude -p`` (``any-llm[agent]``;
  scrubs ``ANTHROPIC_API_KEY`` so it never silently bills the API),
- ``codex-cli`` — CodexHarness (``any-llm[agent]``),
- ``claude-code-sdk`` — the OAuth OS session via ``claude-agent-sdk``
  (``any-llm[claude-code-sdk]``),
- ``anthropic-api`` — per-token Messages API (``any-llm[anthropic]``),
- ``openai-compatible`` — any ``chat/completions`` endpoint (``any-llm[openai]``).

Backends **fail loud** with :class:`AnyLLMError`; the host translates it into its
own error taxonomy — or catches it to degrade — at its own seam. Design law (hide
compute, surface state): ``complete`` is clean and swappable; provider
*availability* is surfaced (``available()``) so a host fails loud rather than
silently degrading.

Evolved from v0.1's sync ``complete(prompt) -> str`` per ADR 0007 (the
monotonicity test); v0.1.0 stays tagged for consumers that have not upgraded.
v0.5.0 adds :mod:`any_llm.cost` (a :class:`CostPolicy` + :func:`with_cost_guard`
that refuse expensive/metered spend before the call) — purely additive.
v0.6.0 adds :func:`resolve_provider` + :data:`DEFAULT_ORDER` (ordered
auto-selection with runtime fallback: walk a priority order, keep the usable
backends, fold them into one provider that advances to the next on a *retryable*
failure — a ``CostViolation`` propagates instead, never spending to recover) —
also purely additive.
"""

from __future__ import annotations

from any_llm.accounting import anthropic_cost_usd, extract_token_counts
from any_llm.base import Completion, Effort, LLMProvider, PromptParts, ProviderName, StructuredProvider, require_structured
from any_llm.cost import (
    DEFAULT_COST_POLICY,
    CostPolicy,
    CostViolation,
    assert_within_budget,
    with_cost_guard,
)
from any_llm.errors import AnyLLMError
from any_llm.providers import (
    AnthropicApiAdapter,
    ClaudeCodeCliAdapter,
    ClaudeCodeSdkAdapter,
    CodexCliAdapter,
    OpenAICompatibleAdapter,
)
from any_llm.select import DEFAULT_ORDER, DEFAULT_PROVIDER, build_adapter, resolve_first, resolve_provider

__all__ = [
    "DEFAULT_COST_POLICY",
    "DEFAULT_ORDER",
    "DEFAULT_PROVIDER",
    "AnthropicApiAdapter",
    "AnyLLMError",
    "ClaudeCodeCliAdapter",
    "ClaudeCodeSdkAdapter",
    "CodexCliAdapter",
    "Completion",
    "CostPolicy",
    "CostViolation",
    "Effort",
    "LLMProvider",
    "OpenAICompatibleAdapter",
    "PromptParts",
    "ProviderName",
    "StructuredProvider",
    "anthropic_cost_usd",
    "assert_within_budget",
    "build_adapter",
    "extract_token_counts",
    "require_structured",
    "resolve_first",
    "resolve_provider",
    "with_cost_guard",
]
