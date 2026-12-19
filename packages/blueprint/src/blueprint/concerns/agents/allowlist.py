"""`agents.read-only-allowlist`: the settings file carries the allow rules computed from the tool manifest, plus `[settings] allow`."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint import readonly_allowlist, tool_manifest
from blueprint.model import FixedBy, check, failing, not_applicable, not_set_up, passing

if TYPE_CHECKING:
    from blueprint.model import Context, Finding

_PERMS_SHAPE = "a JSON object with list `permissions.allow`"

SETTINGS = ".claude/settings.json"


def _loaded(ctx: Context) -> dict[str, object] | None:
    """The settings object; `{}` when the file is absent; None when it is not a JSON object with a list-or-absent allow.
    Invalid JSON raises: the owner fixes the file, a guess would hide it."""
    raw = ctx.read(SETTINGS)
    if raw is None:
        return {}
    data = json.loads(raw)
    perms = data.get("permissions", {}) if isinstance(data, dict) else None
    if not isinstance(data, dict) or not isinstance(perms, dict):
        return None
    if not isinstance(perms.get("allow", []), list):
        return None
    return dict(data)


def wanted(ctx: Context) -> bool:
    """A repo with agent settings, or one that names allowlist additions, takes the rendered rules."""
    return ctx.read(SETTINGS) is not None or bool(ctx.settings.allow)


def missing(ctx: Context) -> list[str] | None:
    """The computed allow rules the file lacks, in render order; None when the file cannot take them."""
    data = _loaded(ctx)
    if data is None:
        return None
    perms = data.get("permissions", {})
    have = perms.get("allow", []) if isinstance(perms, dict) else []
    return [rule for rule in readonly_allowlist.render_allow(ctx.profile.stacks, ctx.settings.allow) if rule not in have]


def widened(ctx: Context) -> list[str]:
    """Allow rules the file carries that the manifest classes above read: a hand-widened allowlist."""
    data = _loaded(ctx) or {}
    perms = data.get("permissions", {})
    have = perms.get("allow", []) if isinstance(perms, dict) else []
    return [str(rule) for rule in have if tool_manifest.widened(str(rule))]


def merge(text: str, rules: list[str]) -> str:
    """`text` with `rules` appended to `permissions.allow`; every other key and rule stays."""
    data = json.loads(text)
    have = data.setdefault("permissions", {}).setdefault("allow", [])
    have.extend(rule for rule in rules if rule not in have)
    return json.dumps(data, indent=json_indent(text), ensure_ascii=False) + ("\n" if text.endswith("\n") else "")


def json_indent(text: str) -> int:
    for line in text.splitlines()[1:]:
        if line.startswith(" "):
            return len(line) - len(line.lstrip(" "))
    return 2


@check(
    "agents.read-only-allowlist",
    "agent settings carry the permissions computed from the tool manifest (the read rules allowed)",
    layer="agent",
)
def read_only_allowlist(ctx: Context) -> Finding:
    """Computed from blueprint's own manifest (never a worker-editable path); the repo extends allow with `[settings] allow`."""
    if not wanted(ctx):
        return not_applicable("no .claude/settings.json and no `[settings] allow`")
    try:
        lacking = missing(ctx)
    except ValueError as exc:
        return failing(f"{SETTINGS} is not valid JSON: {exc}", "fix the JSON by hand", FixedBy.OWNER)
    if lacking is None:
        return failing(f"{SETTINGS} is not {_PERMS_SHAPE}", "fix the JSON by hand", FixedBy.OWNER)
    wide = widened(ctx)
    if wide:
        return failing(
            f"{SETTINGS} `permissions.allow` carries rule(s) the tool manifest classes above read: {', '.join(wide)}",
            "remove them from `permissions.allow`: a write, network or destructive call asks, never auto-allowed",
            FixedBy.OWNER,
        )
    if lacking:
        return not_set_up(
            f"{SETTINGS} lacks {len(lacking)} computed allow rule(s): {', '.join(lacking)}",
            f"append them to `permissions.allow` in {SETTINGS} (apply does; other rules stay)",
            FixedBy.AUTO,
        )
    return passing("`permissions` carries the rules computed from the tool manifest and the repo's additions")
