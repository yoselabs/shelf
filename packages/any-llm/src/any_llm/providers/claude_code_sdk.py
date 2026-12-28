from __future__ import annotations

import importlib.util
import platform
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from child_env import NotFound, find

from any_llm.accounting import extract_token_counts
from any_llm.base import Completion, ProviderName
from any_llm.errors import AnyLLMError
from any_llm.providers._prompt import flat_system, flat_user

if TYPE_CHECKING:
    from collections.abc import Mapping

    from claude_agent_sdk import ResultMessage

    from any_llm.base import PromptParts

_SDK_MODULE = "claude_agent_sdk"

_CLI_FALLBACK_DIRS = (
    "~/.npm-global/bin",
    "/usr/local/bin",
    "~/.local/bin",
    "~/node_modules/.bin",
    "~/.yarn/bin",
    "~/.claude/local",
)


def _system() -> str:
    return platform.system()


def _home_dirs(env: Mapping[str, str]) -> tuple[Path, ...]:
    home = env.get("HOME")
    dirs: list[Path] = []
    for raw in _CLI_FALLBACK_DIRS:
        if raw.startswith("~/"):
            if home:
                dirs.append(Path(home) / raw[2:])
        else:
            dirs.append(Path(raw))
    return tuple(dirs)


def _find_cli(env: Mapping[str, str]) -> str | None:
    name = "claude"

    spec = importlib.util.find_spec(_SDK_MODULE)
    if spec is None:
        return None
    for root in spec.submodule_search_locations or ():
        bundled = Path(root) / "_bundled" / name
        if bundled.is_file():
            return str(bundled)

    try:
        return str(find(name, env, _home_dirs(env)).path)
    except NotFound:
        return None


_CREDENTIALS_FILE = ".claude/.credentials.json"
_KEYCHAIN_SERVICE = "Claude Code-credentials"
_OAUTH_TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"  # noqa: S105


def _session_credentials_present(env: Mapping[str, str]) -> bool:
    if env.get(_OAUTH_TOKEN_ENV, "").strip():
        return True
    if (home := env.get("HOME")) and (Path(home) / _CREDENTIALS_FILE).is_file():
        return True
    if _system() == "Darwin":
        try:
            security = find("security", env, ("/usr/bin",)).path
        except NotFound:
            return False
        try:
            return (
                subprocess.run(
                    [str(security), "find-generic-password", "-s", _KEYCHAIN_SERVICE],
                    capture_output=True,
                    timeout=5,
                    check=False,
                ).returncode
                == 0
            )
        except (OSError, subprocess.SubprocessError):
            return False
    return False


class ClaudeCodeSdkAdapter:
    name = ProviderName.CLAUDE_CODE_SDK

    def __init__(self, *, env: Mapping[str, str]) -> None:
        self._env = env

    def available(self) -> bool:
        return _find_cli(self._env) is not None and _session_credentials_present(self._env)

    async def complete(
        self,
        *,
        user: str,
        system: tuple[str, ...] | str = (),
        model: str | None = None,
        max_tokens: int = 1024,  # noqa: ARG002
        temperature: float = 0.0,  # noqa: ARG002
        thinking_disabled: bool = True,
        parts: PromptParts | None = None,
    ) -> Completion:
        if not self.available():
            if _find_cli(self._env) is None:
                msg = "claude-agent-sdk: no `claude` CLI found to run"
                hint = "install any-llm[claude-code-sdk] (it bundles the CLI), or use another backend"
            else:
                msg = "claude-agent-sdk: a `claude` CLI is present but no logged-in session was found"
                hint = "run `claude` once to log in, set CLAUDE_CODE_OAUTH_TOKEN, or use another backend"
            raise AnyLLMError(msg, retryable=False, hint=hint)
        from claude_agent_sdk import (  # noqa: PLC0415
            AssistantMessage,
            ClaudeAgentOptions,
            CLIConnectionError,
            CLINotFoundError,
            ResultMessage,
            TextBlock,
            query,
        )

        resolved_model = model or ""
        options = ClaudeAgentOptions(
            **_options_kwargs(model=resolved_model, system=flat_system(parts, system), thinking_disabled=thinking_disabled)
        )
        prompt_str = flat_user(parts, user)

        text_parts: list[str] = []
        result_msg: ResultMessage | None = None
        t0 = time.perf_counter()
        try:
            async for msg in query(prompt=prompt_str, options=options):
                if isinstance(msg, AssistantMessage):
                    if msg.model:
                        resolved_model = msg.model
                    text_parts += [b.text for b in msg.content if isinstance(b, TextBlock)]
                elif isinstance(msg, ResultMessage):
                    result_msg = msg
        except (CLINotFoundError, CLIConnectionError) as exc:
            msg = f"Claude Code CLI unavailable: {exc}"
            raise AnyLLMError(msg, retryable=False, hint="install Claude Code or set ANTHROPIC_API_KEY") from exc
        except Exception as exc:
            msg = f"claude-agent-sdk query failed: {exc!r}"
            raise AnyLLMError(msg, retryable=True) from exc
        latency_ms = int((time.perf_counter() - t0) * 1000)

        prompt_tokens = completion_tokens = 0
        cost_usd = 0.0
        if result_msg is not None:
            cost_usd = float(result_msg.total_cost_usd or 0.0)
            prompt_tokens, completion_tokens, _, _ = extract_token_counts(result_msg.usage or {})
        return Completion(
            text="".join(text_parts),
            model=resolved_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            raw=_result_raw(result_msg),
        )


def _options_kwargs(*, model: str, system: str, thinking_disabled: bool) -> dict[str, Any]:  # pyrefly: ignore[explicit-any]
    from claude_agent_sdk import ThinkingConfigDisabled  # noqa: PLC0415

    kwargs: dict[str, Any] = {  # pyrefly: ignore[explicit-any]
        "model": model,
        "tools": [],
        "max_turns": 1,
        "system_prompt": system,
        "setting_sources": [],
        "skills": [],
        "extra_args": {"disable-slash-commands": None},
        "mcp_servers": {},
        "strict_mcp_config": True,
        "agents": {},
    }
    if thinking_disabled:
        kwargs["thinking"] = ThinkingConfigDisabled(type="disabled")
        kwargs["max_thinking_tokens"] = 0
        kwargs["effort"] = "low"
    return {k: v for k, v in kwargs.items() if v is not None}


def _result_raw(result_msg: ResultMessage | None) -> dict[str, object] | None:
    if result_msg is None:
        return None
    return {
        "is_error": result_msg.is_error,
        "stop_reason": result_msg.stop_reason,
        "session_id": result_msg.session_id,
        "usage": result_msg.usage,
        "num_turns": getattr(result_msg, "num_turns", None),
    }


__all__ = ["ClaudeCodeSdkAdapter"]
