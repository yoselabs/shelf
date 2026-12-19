"""The permissions rendered into an agent settings file (shelf-nbmm.107, .154).

`allow` is computed from the tool manifest for the repo's detected stacks, then the repo's `[settings] allow` additions; `deny` is the
manifest's never-rules. Nothing here is a typed list: the manifest is the one source.
"""

from __future__ import annotations

from blueprint import tool_manifest


def render_allow(stacks: tuple[str, ...], additions: tuple[str, ...]) -> list[str]:
    """The manifest's read rules, then the repo's additions in order, each rule once."""
    return list(dict.fromkeys((*tool_manifest.allow(stacks), *additions)))


def render_deny(stacks: tuple[str, ...]) -> list[str]:
    return list(tool_manifest.deny(stacks))


def render_permissions(stacks: tuple[str, ...], additions: tuple[str, ...]) -> dict[str, dict[str, list[str]]]:
    """The `permissions` block of an agent settings file."""
    return {"permissions": {"allow": render_allow(stacks, additions), "deny": render_deny(stacks)}}
