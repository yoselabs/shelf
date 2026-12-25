from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from any_llm.base import Completion, ProviderName
from any_llm.errors import AnyLLMError
from any_llm.providers._prompt import flat_system, flat_user

if TYPE_CHECKING:
    from collections.abc import Mapping

    from openai import AsyncOpenAI

    from any_llm.base import PromptParts


class OpenAICompatibleAdapter:
    name = ProviderName.OPENAI_COMPATIBLE

    def __init__(
        self,
        *,
        env: Mapping[str, str],
        base_url: str = "",
        api_key_env: str = "OPENAI_API_KEY",
        default_model: str = "",
        max_retries: int = 2,
    ) -> None:
        self._env = env
        self._base_url = base_url
        self._api_key_env = api_key_env
        self._max_retries = max_retries
        self.default_model = default_model

    def available(self) -> bool:
        return bool(self._env.get(self._api_key_env, "").strip())

    def _client(self) -> AsyncOpenAI:
        key = self._env.get(self._api_key_env, "").strip()
        if not key:
            msg = f"no OpenAI-compatible API key (env {self._api_key_env})"
            raise AnyLLMError(msg, retryable=False, hint="set the key or configure another provider")
        from openai import AsyncOpenAI  # noqa: PLC0415

        endpoint = (self._base_url or "").strip()
        if endpoint:
            return AsyncOpenAI(api_key=key, base_url=endpoint, max_retries=self._max_retries)
        return AsyncOpenAI(api_key=key, max_retries=self._max_retries)

    async def complete(
        self,
        *,
        user: str,
        system: tuple[str, ...] | str = (),
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        thinking_disabled: bool = True,  # noqa: ARG002
        parts: PromptParts | None = None,
    ) -> Completion:
        from openai import APIError  # noqa: PLC0415

        client = self._client()
        model_id = model or self.default_model
        messages: list[dict[str, str]] = []
        system_str = flat_system(parts, system)
        if system_str:
            messages.append({"role": "system", "content": system_str})
        messages.append({"role": "user", "content": flat_user(parts, user)})
        kwargs: dict[str, Any] = {"model": model_id, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}  # pyrefly: ignore[explicit-any]

        t0 = time.perf_counter()
        try:
            response = await client.chat.completions.create(**kwargs)
        except APIError as exc:
            status = getattr(exc, "status_code", None)
            retryable = status is None or status >= 500 or status == 429
            msg = f"OpenAI-compatible API error: {exc}"
            raise AnyLLMError(msg, retryable=retryable) from exc
        latency_ms = int((time.perf_counter() - t0) * 1000)

        text = response.choices[0].message.content or "" if response.choices else ""
        usage = response.usage
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0) if usage is not None else 0
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0) if usage is not None else 0
        return Completion(
            text=text,
            model=getattr(response, "model", model_id) or model_id,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=0.0,
            latency_ms=latency_ms,
        )


__all__ = ["OpenAICompatibleAdapter"]
