from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from child_env import build_env

from any_llm.base import Completion, ProviderName
from any_llm.errors import AnyLLMError
from any_llm.providers._agent import complete_run
from any_llm.providers._child import CLAUDE_ENV, program
from any_llm.providers._prompt import flat_system, flat_user

try:
    import any_agent
except ImportError:
    any_agent = None

if TYPE_CHECKING:
    from collections.abc import Mapping

    from any_llm.base import PromptParts


class ClaudeCodeCliAdapter:
    name = ProviderName.CLAUDE_CODE_CLI

    def __init__(self, *, env: Mapping[str, str]) -> None:
        self._env = env

    def available(self) -> bool:
        return any_agent is not None and program("claude", self._env) is not None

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
        del max_tokens, temperature, thinking_disabled
        if any_agent is None:
            msg = "any-agent is not installed"
            raise AnyLLMError(msg, retryable=False, hint="install any-llm[agent]")
        exe = program("claude", self._env)
        if exe is None:
            msg = "claude CLI not found on PATH"
            raise AnyLLMError(msg, retryable=False, hint="install Claude Code or pick another provider")
        harness = any_agent.ClaudeHarness(env=self._env)
        inputs = any_agent.LaunchInputs(
            exe=str(exe),
            cwd=str(Path.cwd()),
            model=model or "",
            effort="low",
            prompt=flat_user(parts, user),
            system=flat_system(parts, system),
            env=build_env(self._env, allow=CLAUDE_ENV),
            sealed=True,
        )
        try:
            spec = harness.launch_spec(inputs)
        except ValueError as exc:
            harness.cleanup()
            raise AnyLLMError(str(exc), retryable=False, hint="unset the variable, or use an API-key provider on purpose") from exc
        result = await complete_run(any_agent, harness, spec, model or "")
        envelope = harness.evidence.final
        if envelope is None or not isinstance(envelope.get("result"), str):
            msg = "claude CLI JSON lacked a string `result`"
            raise AnyLLMError(msg, retryable=False)
        return result


__all__ = ["ClaudeCodeCliAdapter"]
