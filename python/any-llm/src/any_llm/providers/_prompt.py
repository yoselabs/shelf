from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from any_llm.base import PromptParts


def resolve_system(system: tuple[str, ...] | str) -> str:
    if isinstance(system, tuple):
        return "\n\n".join(system) if system else ""
    return system


def flat_system(parts: PromptParts | None, system: tuple[str, ...] | str) -> str:
    if parts is not None and parts.cache_prefix != "":
        return parts.system
    return resolve_system(system)


def flat_user(parts: PromptParts | None, user: str) -> str:
    if parts is not None and parts.cache_prefix != "":
        return parts.cache_prefix + parts.tail
    return user


__all__ = ["flat_system", "flat_user", "resolve_system"]
