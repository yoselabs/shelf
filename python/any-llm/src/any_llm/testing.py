from __future__ import annotations

from typing import TYPE_CHECKING, Final, Protocol

from any_llm.providers.claude_code_cli import ClaudeCodeCliAdapter
from any_llm.providers.claude_code_sdk import ClaudeCodeSdkAdapter
from any_llm.providers.codex_cli import CodexCliAdapter

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["SCRUBBED_ENV", "hermetic_llm_env"]

SCRUBBED_ENV: Final = (
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "OPENAI_MODEL",
    "CLAUDE_CODE_OAUTH_TOKEN",
)


class _Patch(Protocol):
    def delenv(self, name: str, raising: bool = ...) -> None: ...  # noqa: FBT001
    def setattr(self, target: object, name: str, value: object, raising: bool = ...) -> None: ...  # noqa: FBT001


def _unavailable(_self: object) -> bool:
    return False


def hermetic_llm_env(monkeypatch: _Patch, *, extra_env: Iterable[str] = ()) -> None:
    for name in (*SCRUBBED_ENV, *extra_env):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ClaudeCodeCliAdapter, "available", _unavailable)
    monkeypatch.setattr(ClaudeCodeSdkAdapter, "available", _unavailable)
    monkeypatch.setattr(CodexCliAdapter, "available", _unavailable)
