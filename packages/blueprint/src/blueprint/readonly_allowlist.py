from __future__ import annotations

from blueprint import tool_manifest


def render_allow(stacks: tuple[str, ...], additions: tuple[str, ...]) -> list[str]:
    return list(dict.fromkeys((*tool_manifest.allow(stacks), *additions)))


def render_permissions(stacks: tuple[str, ...], additions: tuple[str, ...]) -> dict[str, dict[str, list[str]]]:
    return {"permissions": {"allow": render_allow(stacks, additions)}}
