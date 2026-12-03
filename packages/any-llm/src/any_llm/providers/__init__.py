"""The shipped completion backends. Each implements :class:`~any_llm.base.LLMProvider`."""

from __future__ import annotations

from any_llm.providers.anthropic_api import AnthropicApiAdapter
from any_llm.providers.claude_code_cli import ClaudeCodeCliAdapter
from any_llm.providers.claude_code_sdk import ClaudeCodeSdkAdapter
from any_llm.providers.codex_cli import CodexCliAdapter
from any_llm.providers.openai_compatible import OpenAICompatibleAdapter

__all__ = [
    "AnthropicApiAdapter",
    "ClaudeCodeCliAdapter",
    "ClaudeCodeSdkAdapter",
    "CodexCliAdapter",
    "OpenAICompatibleAdapter",
]
