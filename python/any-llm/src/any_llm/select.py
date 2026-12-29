from __future__ import annotations

from typing import TYPE_CHECKING

from any_llm.base import ProviderName
from any_llm.errors import AnyLLMError
from any_llm.providers import (
    AnthropicApiAdapter,
    ClaudeCodeCliAdapter,
    ClaudeCodeSdkAdapter,
    CodexCliAdapter,
    OpenAICompatibleAdapter,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping, Sequence

    from any_llm.base import Completion, LLMProvider, PromptParts

DEFAULT_PROVIDER = ProviderName.CLAUDE_CODE_CLI

DEFAULT_ORDER: tuple[ProviderName, ...] = (
    ProviderName.CLAUDE_CODE_CLI,
    ProviderName.CODEX_CLI,
    ProviderName.CLAUDE_CODE_SDK,
    ProviderName.ANTHROPIC_API,
    ProviderName.OPENAI_COMPATIBLE,
)

_KNOWN = tuple(ProviderName)


def build_adapter(provider: str, config: dict[str, object] | None = None, *, env: Mapping[str, str]) -> LLMProvider:
    cfg = config or {}
    if provider == ProviderName.CLAUDE_CODE_CLI:
        adapter: LLMProvider = ClaudeCodeCliAdapter(env=env)
    elif provider == ProviderName.CODEX_CLI:
        adapter = CodexCliAdapter(env=env)
    elif provider == ProviderName.CLAUDE_CODE_SDK:
        adapter = ClaudeCodeSdkAdapter(env=env)
    elif provider == ProviderName.ANTHROPIC_API:
        raw = cfg.get("anthropic_api")
        api_cfg: dict[str, object] = raw if isinstance(raw, dict) else {}
        adapter = AnthropicApiAdapter(env=env, api_key_env=str(api_cfg.get("api_key_env", "ANTHROPIC_API_KEY")))
    elif provider == ProviderName.OPENAI_COMPATIBLE:
        raw = cfg.get("openai_compatible")
        oai_cfg: dict[str, object] = raw if isinstance(raw, dict) else {}
        adapter = OpenAICompatibleAdapter(
            env=env,
            base_url=str(oai_cfg.get("base_url", "")),
            api_key_env=str(oai_cfg.get("api_key_env", "OPENAI_API_KEY")),
            default_model=str(oai_cfg.get("default_model", "")),
        )
    else:
        msg = f"unknown LLM provider: {provider!r}"
        raise AnyLLMError(msg, hint=f"use one of: {', '.join(_KNOWN)}")

    if not adapter.available():
        msg = f"LLM provider {provider!r} is configured but not usable on this machine"
        raise AnyLLMError(msg, hint="install the CLI/SDK or set the API key")
    return adapter


class _FallbackProvider:
    __slots__ = ("_providers",)

    def __init__(self, providers: Sequence[LLMProvider]) -> None:
        self._providers = tuple(providers)

    @property
    def name(self) -> ProviderName:
        return self._providers[0].name

    def available(self) -> bool:
        return any(p.available() for p in self._providers)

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
        last: AnyLLMError | None = None
        for provider in self._providers:
            try:
                return await provider.complete(
                    user=user,
                    system=system,
                    model=model,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    thinking_disabled=thinking_disabled,
                    parts=parts,
                )
            except AnyLLMError as exc:
                if not exc.retryable:
                    raise
                last = exc
        assert last is not None  # noqa: S101
        raise last


def resolve_provider(
    order: Sequence[ProviderName | str] = DEFAULT_ORDER,
    config: dict[str, object] | None = None,
    *,
    env: Mapping[str, str],
    wrap: Callable[[LLMProvider], LLMProvider] | None = None,
) -> LLMProvider | None:
    built = list(_survivors(order, config, env=env, wrap=wrap))
    if not built:
        return None
    if len(built) == 1:
        return built[0]
    return _FallbackProvider(built)


def resolve_first(
    order: Sequence[ProviderName | str] = DEFAULT_ORDER,
    config: dict[str, object] | None = None,
    *,
    env: Mapping[str, str],
    wrap: Callable[[LLMProvider], LLMProvider] | None = None,
) -> LLMProvider | None:
    return next(_survivors(order, config, env=env, wrap=wrap), None)


def _survivors(
    order: Sequence[ProviderName | str],
    config: dict[str, object] | None,
    *,
    env: Mapping[str, str],
    wrap: Callable[[LLMProvider], LLMProvider] | None,
) -> Iterator[LLMProvider]:
    for name in order:
        try:
            provider = build_adapter(str(name), config, env=env)
        except AnyLLMError:
            continue
        yield wrap(provider) if wrap is not None else provider


__all__ = ["DEFAULT_ORDER", "DEFAULT_PROVIDER", "build_adapter", "resolve_first", "resolve_provider"]
